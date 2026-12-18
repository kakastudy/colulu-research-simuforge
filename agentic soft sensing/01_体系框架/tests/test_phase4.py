import numpy as np
import pandas as pd

from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.intelligence.diagnosis import causal_residual_signal, diagnose, diagnosis_metrics, fit_diagnosis_stats, inject_events
from agentic_soft_sensing.intelligence.features import feature_intelligence
from agentic_soft_sensing.intelligence.llm import OptionalLLMPlanner
from agentic_soft_sensing.intelligence.operators import dependency_closure, operator_benchmark
from agentic_soft_sensing.intelligence.uncertainty import calibrate_uncertainty, evaluate_uncertainty
from agentic_soft_sensing.registry import Registry


CFG = load_yaml("phase4.yaml")["phase4"]


def _frame(n=200, groups=("a", "b", "c")):
    rng = np.random.default_rng(7)
    data = {}
    features = []
    for group in groups:
        base = rng.normal(size=n)
        data[f"latest__{group}"] = base
        data[f"mean6h__{group}"] = base * .8 + rng.normal(scale=.2, size=n)
        features.extend([f"latest__{group}", f"mean6h__{group}"])
    for name in ("last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"):
        data[name] = rng.normal(size=n); features.append(name)
    frame = pd.DataFrame(data)
    frame["target"] = frame.last_si * .5 + frame.latest__a * .3 + rng.normal(scale=.1, size=n)
    frame["target_time"] = pd.date_range("2020-01-01", periods=n, freq="h")
    frame["origin_time"] = frame.target_time - pd.Timedelta(minutes=60)
    return frame, features


def test_causal_residual_excludes_current_and_unreleased_labels():
    frame = pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=4, freq="h")})
    frame["origin_time"] = frame.target_time - pd.Timedelta(minutes=60)
    cfg = {**CFG, "diagnosis_residual_window": 12, "diagnosis_residual_ewma_alpha": .2}
    y = np.array([1., 2., 3., 4.]); pred = np.zeros(4)
    signal0 = causal_residual_signal(frame, pred, y, 0, cfg)
    signal120 = causal_residual_signal(frame, pred, y, 120, cfg)
    assert signal0[0] == 0 and signal0[1] == 1
    assert signal120[0] == 0 and signal120[1] == 0 and signal120[2] == 0 and signal120[3] == 1


def test_injected_events_have_known_truth_and_stuck_is_constant():
    frame, features = _frame(300)
    groups = ["a", "b", "c"]
    stats = fit_diagnosis_stats(frame.iloc[:150], groups, .1, groups)
    cfg = {**CFG, "diagnosis_event_length_rows": 20, "diagnosis_start_jitter_rows": 0}
    injected = inject_events(frame, features, groups, groups, stats, cfg, 42, 1)
    assert len(injected["events"]) == 5
    assert (injected["truth"] == "sensor_stuck").sum() == 20
    event = next(item for item in injected["events"] if item["type"] == "sensor_stuck")
    assert injected["X"].loc[event["start"]:event["end"] - 1, "latest__b"].nunique() == 1
    assert (injected["truth"] == "target_shift").sum() == 20


def test_verified_diagnosis_requires_persistence():
    n = 8
    signals = {"max_z": np.array([0, 4, 4, 4, 0, 0, 0, 0.]), "count_z3": np.array([0, 1, 1, 1, 0, 0, 0, 0]), "count_z2": np.array([0, 1, 1, 1, 0, 0, 0, 0]), "stuck": np.zeros(n, dtype=bool)}
    stats = fit_diagnosis_stats(pd.DataFrame({"latest__a": [0., 1.]}), ["a"], .1, ["a"])
    cfg = {**CFG, "diagnosis_persistence_rows": 3}
    d1, _ = diagnose(signals, np.zeros(n), stats, cfg, "D1_zscore")
    d3, _ = diagnose(signals, np.zeros(n), stats, cfg, "D3_agent_verified")
    assert d1[1] == "sensor_bias" and d3[1] == "normal" and d3[3] == "sensor_bias"


def test_preexisting_alarm_is_not_counted_as_new_event_detection():
    truth = np.array(["normal"] * 10 + ["sensor_bias"] * 10, dtype=object)
    pred = np.array(["sensor_bias"] * 20, dtype=object)
    ids = np.array([-1] * 10 + [0] * 10)
    event = [{"event_id": 0, "type": "sensor_bias", "start": 10, "end": 20}]
    result = diagnosis_metrics(truth, pred, ids, event, pre_window=5)
    assert result["events"][0]["preexisting_same_type"]
    assert not result["events"][0]["correct_type"]


def test_operator_planner_expands_dependencies():
    registry = Registry()
    assert dependency_closure("op.knn_imputation", registry) == ["op.standard_scaling", "op.knn_imputation"]
    result = operator_benchmark(registry)
    summary = {row["method"]: row for row in result["summary"]}
    assert summary["O2_rules"]["dependency_complete_rate"] == 1.0
    assert summary["O3_agent"]["selection_correct_rate"] == 1.0


def test_uncertainty_calibration_and_llm_status():
    y = np.linspace(0, 1, 100)
    record = {"scenario": "clean", "split": "validation", "seed": None, "y": y, "base_pred": y + .05, "ensemble_mean": y + .04, "ensemble_std": np.full(100, .02), "state": np.array(["low"] * 100)}
    cfg = {**CFG, "uncertainty_state_min_rows": 10}
    calibration = calibrate_uncertainty([record], cfg)
    rows = evaluate_uncertainty(record, calibration, .75, cfg)
    assert len(rows) == 4
    assert rows[0]["coverage"] == 0.0
    assert rows[1]["coverage"] >= .9 and rows[1]["mean_width"] > 0
    assert OptionalLLMPlanner().status()["status"] == "not_configured"


def test_feature_stability_outputs_downstream_benchmark():
    frame, features = _frame(240)
    groups = ["a", "b", "c"]
    cfg = {**CFG, "feature_blocks": 2, "feature_permutations": 1, "feature_top_k": 2}
    result = feature_intelligence(frame.iloc[:200], frame.iloc[200:220], frame.iloc[220:], features, groups, cfg)
    assert len(result["stable_order"]) == 3
    assert len(result["downstream"]) == 5
    assert all(row["test"]["rmse"] >= 0 for row in result["downstream"])
