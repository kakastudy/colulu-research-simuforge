import sys

import numpy as np
import pandas as pd

from agentic_soft_sensing.adaptation.strategies import fit_ridge
from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.intelligence.diagnosis import fit_diagnosis_stats
from agentic_soft_sensing.lifecycle.admission import AdmissionEvidence, AdmissionGate, gate_stress_cases
from agentic_soft_sensing.lifecycle.events import drift_metrics, inject_lifecycle_events, propagate_label_history
from agentic_soft_sensing.lifecycle.experiment import _history, _safe_predict, _simulate
from agentic_soft_sensing.lifecycle.gate import OutputGate
from agentic_soft_sensing.lifecycle.manager import LifecycleManager
from agentic_soft_sensing.lifecycle.sandbox import Sandbox, SandboxResult, sandbox_stress_cases
from agentic_soft_sensing.lifecycle.strategies import OnlineResidualModel, model_fingerprint


CFG = load_yaml("phase5.yaml")["phase5"]
GROUPS = ["a", "b", "c"]
FEATURES = [f"latest__{g}" for g in GROUPS] + [f"mean6h__{g}" for g in GROUPS] + ["last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"]


def _frame(n=200, start="2020-01-01", target=.42):
    data = {name: np.zeros(n) for name in FEATURES}
    data["target"] = np.full(n, target, dtype=float)
    data["target_time"] = pd.date_range(start, periods=n, freq="h")
    data["origin_time"] = data["target_time"] - pd.Timedelta(minutes=60)
    return pd.DataFrame(data)


class MarkerModel:
    def predict(self, X):
        return np.where(X["latest__a"].to_numpy() < .5, .4, 2.0)


def test_admission_rejects_bad_candidates_and_keeps_current():
    cases = {item["case"]: item for item in gate_stress_cases(CFG)}
    assert cases["good"]["accepted"]
    assert all(not item["accepted"] for name, item in cases.items() if name != "good")
    assert "insufficient_shadow_evidence" in cases["insufficient_evidence"]["reasons"]
    assert "risk_increase" in cases["risk_increase"]["reasons"]
    assert "input_missing_fraction_exceeded" in cases["input_missing"]["reasons"]
    gate = AdmissionGate({**CFG, "require_human_approval": True})
    evidence = AdmissionEvidence(CFG["min_shadow_rows"], .2, .18, .1, .1, .9, np.full(CFG["min_shadow_rows"], .4))
    assert "human_approval_required" in gate.decide(evidence).reasons


def test_history_only_uses_released_labels_at_boundary():
    initial = _frame(4, start="2019-12-31", target=.1)
    test = _frame(6, start="2020-01-01", target=.2)
    X = test[FEATURES].copy(); y = np.array([10., 20., 30., 40., 50., 60.])
    cfg = {**CFG, "history_window_rows": 100}
    h0 = _history(initial, test, X, y, 3, 0, FEATURES, cfg)
    h120 = _history(initial, test, X, y, 3, 120, FEATURES, cfg)
    assert h0.target.tail(3).tolist() == [10., 20., 30.]
    assert h120.target.tail(1).tolist() == [10.]
    assert (h120.target_time + pd.Timedelta(minutes=120) <= test.origin_time.iloc[3]).all()


def test_target_interventions_propagate_only_after_release():
    initial = _frame(4, start="2019-12-31", target=.1)
    test = _frame(6, start="2020-01-01", target=.2)
    X = test[FEATURES].copy(); y = np.array([.9, .2, .2, .2, .2, .2])
    x0 = propagate_label_history(initial, test, X, y, 0)
    x120 = propagate_label_history(initial, test, X, y, 120)
    assert x0.loc[1, "last_si"] == .9
    assert x120.loc[1, "last_si"] == .1
    assert x120.loc[3, "last_si"] == .9


def test_events_have_known_truth_and_input_quality_is_grouped():
    frame = _frame(1200)
    stats = fit_diagnosis_stats(frame, GROUPS, .1, GROUPS)
    cfg = {**CFG, "event_length_rows": 30, "event_start_jitter_rows": 0, "input_quality_fraction": .34}
    injected = inject_lifecycle_events(frame, FEATURES, GROUPS, GROUPS, stats, cfg, 42)
    assert len(injected["events"]) == len(cfg["event_types"])
    assert all((injected["truth"] == event["type"]).sum() == 30 for event in injected["events"])
    assert ((injected["y"] >= cfg["physical_min"]) & (injected["y"] <= cfg["physical_max"])).all()
    event = next(item for item in injected["events"] if item["type"] == "input_quality")
    assert injected["X"].loc[event["start"]:event["end"] - 1, "latest__a"].isna().all()
    assert injected["X"].loc[event["start"]:event["end"] - 1, "mean6h__a"].isna().all()


def test_drift_event_excludes_preexisting_alarm():
    truth = np.array(["normal"] * 10 + ["sensor_bias"] * 10, dtype=object)
    flag = np.ones(20, dtype=bool)
    events = [{"event_id": 0, "type": "sensor_bias", "start": 10, "end": 20, "start_time": "a", "end_time": "b", "groups": ["a"]}]
    metrics, rows = drift_metrics(flag, truth, events, pre_window=5)
    assert metrics["fp"] == 10 and metrics["tp"] == 10
    assert rows[0]["preexisting_alarm"] and not rows[0]["detected"] and rows[0]["delay_rows"] is None


def test_sandbox_isolates_exception_and_timeout():
    rows = {item["case"]: item for item in sandbox_stress_cases(CFG)}
    assert rows["good"]["success"] and rows["good"]["error"] is None
    assert not rows["exception"]["success"] and "deliberate sandbox failure" in rows["exception"]["error"]
    assert not rows["timeout"]["success"] and rows["timeout"]["error"] == "sandbox_timeout"
    if sys.platform.startswith("linux"):
        assert rows["good"]["memory_limit_enforced"]


def test_version_fingerprint_and_rollback_restore_stable():
    train = _frame(80)
    train["target"] = np.linspace(.3, .5, len(train))
    base = fit_ridge(train[FEATURES], train.target.to_numpy(), 1.0)
    manager = LifecycleManager(base)
    original = model_fingerprint(base)
    candidate = fit_ridge(train[FEATURES], train.target.to_numpy() + .1, 1.0)
    manager.deploy(candidate, "v1", {"rmse": .1})
    assert manager.current_version == "v1" and model_fingerprint(manager.current) != original
    manager.rollback("deliberate_test", {"active_rmse": .3, "stable_rmse": .1})
    assert manager.current_version == "v0_base" and model_fingerprint(manager.current) == original
    assert manager.history[-1]["action"] == "rollback"


def test_output_gate_checks_physical_bounds():
    assert OutputGate.validate(np.array([.4, .5]), 2, (0.0, 5.0)).accepted
    assert not OutputGate.validate(np.array([.4, 6.0]), 2, (0.0, 5.0)).accepted


def test_runtime_fallback_is_row_wise():
    test = _frame(3, target=.4)
    test.loc[1, "latest__a"] = 1.0
    class BadModel:
        def predict(self, X):
            return np.where(X["latest__a"].to_numpy() < .5, .4, 6.0)
    output, reasons, invalid = _safe_predict(BadModel(), test[FEATURES], np.full(3, .42), CFG)
    assert invalid.tolist() == [False, True, False]
    assert output.tolist() == [.4, .42, .4]
    assert reasons


def test_online_model_clips_extreme_features_and_residuals():
    train = _frame(100, target=.4)
    train["latest__a"] = np.linspace(-1, 1, len(train))
    train["target"] = .4 + .1 * train.latest__a
    base = fit_ridge(train[FEATURES], train.target.to_numpy(), 1.0)
    model = OnlineResidualModel(base, train, FEATURES, CFG, 42)
    extreme = train.iloc[[0]][FEATURES].copy(); extreme.loc[:, "latest__a"] = 1e6
    transformed = model._transform(extreme)
    assert np.isfinite(transformed).all() and np.abs(transformed).max() <= CFG["online_feature_clip"]
    model.update(extreme, np.array([100.0]))
    assert model.residual_clip_count == 1 and np.isfinite(model.sgd.coef_).all()


def test_s5_rolls_back_a_candidate_that_passes_shadow_but_fails_after_deploy(monkeypatch):
    train = _frame(120, start="2019-12-01", target=.42)
    validation = _frame(120, start="2019-12-06", target=.42)
    test = _frame(120, start="2019-12-11", target=.4)
    test.loc[20:, "latest__a"] = 1.0
    base = fit_ridge(train[FEATURES], train.target.to_numpy(), 1.0)
    base_pred = base.predict(test[FEATURES])
    drift = {"persistent": np.zeros(len(test), dtype=bool)}
    drift["persistent"][:20] = True
    cfg = {**CFG, "chunk_rows": 20, "history_window_rows": 120, "shadow_rows": 10, "min_shadow_rows": 10, "min_fit_rows": 20, "monitor_window_chunks": 2, "monitor_min_rows": 10, "rollback_persistence_chunks": 2, "rollback_cooldown_chunks": 2, "proposal_cooldown_chunks": 1}
    monkeypatch.setattr(Sandbox, "run", lambda self, function, *args, **kwargs: SandboxResult(True, MarkerModel(), elapsed_seconds=.001))
    s4 = _simulate("S4_shadow", train, validation, test, test[FEATURES], test.target.to_numpy(), base, base_pred, FEATURES, drift, .1, cfg, 0, 42)
    s5 = _simulate("S5_gated", train, validation, test, test[FEATURES], test.target.to_numpy(), base, base_pred, FEATURES, drift, .1, cfg, 0, 42)
    assert s4["updates"] == 1 and s4["rollback_count"] == 0 and s4["wrong_updates"] == 1
    assert s5["updates"] == 1 and s5["rollback_count"] == 1 and s5["rollback_success_rate"] == 1.0
    assert s5["wrong_updates"] == 1 and s5["version_switches"] == 2
    assert any(item["action"] == "rollback" for item in s5["decisions"])
