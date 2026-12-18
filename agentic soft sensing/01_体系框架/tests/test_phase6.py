import numpy as np
import pandas as pd

from agentic_soft_sensing.ablation.missing import ACTIONS, E6Imputers, calibrate_missing, select_actions
from agentic_soft_sensing.ablation.models import regimes
from agentic_soft_sensing.ablation.operators import operator_benchmark, retrieval_benchmark
from agentic_soft_sensing.ablation.statistics import block_errors, holm_adjust, paired_bootstrap, rolling_folds
from agentic_soft_sensing.ablation.variants import lifecycle_config, variant_catalog
from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.lifecycle.admission import AdmissionEvidence, AdmissionGate
from agentic_soft_sensing.lifecycle.experiment import _simulate
from agentic_soft_sensing.lifecycle.sandbox import Sandbox, SandboxResult
from agentic_soft_sensing.lifecycle.strategies import shadow_metrics
from agentic_soft_sensing.registry import Registry
from agentic_soft_sensing.adaptation.strategies import fit_ridge


CFG = load_yaml("phase6.yaml")["phase6"]
E5 = load_yaml("phase5.yaml")["phase5"]


def _frame(n=300):
    times = pd.date_range("2020-01-01", periods=n, freq="h")
    return pd.DataFrame({"target_time": times, "origin_time": times - pd.Timedelta(minutes=60), "target": np.linspace(.2, .8, n), "last_si": np.linspace(.2, .8, n), "latest__Th": np.sin(np.arange(n))})


def test_rolling_folds_are_expanding_and_tests_disjoint():
    frame = _frame(1000)
    folds = rolling_folds(frame, [.55, .70, .85], .075, .075)
    assert len(folds) == 3
    assert [len(item["train"]) for item in folds] == [550, 700, 850]
    assert all(item["train"].target_time.max() < item["validation"].target_time.min() < item["test"].target_time.min() for item in folds)
    assert folds[0]["test"].target_time.max() < folds[1]["test"].target_time.min()
    assert folds[1]["test"].target_time.max() < folds[2]["test"].target_time.min()


def test_regimes_use_train_only_quantiles():
    frame = _frame(400); train = frame.iloc[:300]; test = frame.iloc[300:]
    masks, thresholds = regimes(train, test, ["last_si"], [.25, .75])
    assert thresholds["last_si"]["low"] == np.quantile(train.last_si, .25)
    assert masks["last_si:low"].sum() == 0 and masks["last_si:high"].sum() == len(test)
    assert masks["all"].all()


def test_missing_policy_ablation_removes_critical_knowledge():
    groups = ["a", "b", "c"]; n = 120
    mask = np.zeros((n, len(groups)), dtype=bool); mask[:, 0] = True
    y = np.linspace(.2, .8, n)
    predictions = {"median": y + .2, "knn": y + .1, "label_history": y + .3}
    cfg = {**CFG, "minimum_state_rows": 10}
    full = calibrate_missing([{"mask": mask, "y": y, "predictions": predictions}], groups, ["a"], cfg)
    stripped = calibrate_missing([{"mask": mask, "y": y, "predictions": predictions}], groups, [], cfg)
    assert full["critical_groups"] == ["a"] and stripped["critical_groups"] == []
    assert set(select_actions(full, mask, groups)) == {"knn"}
    assert set(select_actions(stripped, mask, groups)) == {"knn"}
    assert set(full["states"]) != set(stripped["states"])


def test_knn_preserves_observed_values_and_is_train_fitted():
    frame = pd.DataFrame({"x": np.arange(100.0), "y": np.arange(100.0) * .5})
    cfg = {**CFG, "knn_reference_rows": 30, "knn_neighbors": 3}
    imputer = E6Imputers(frame.iloc[:80], ["x", "y"], cfg)
    X = frame.iloc[80:90].copy(); X.loc[X.index[0], "x"] = np.nan
    out = imputer.transform(X)
    assert np.isfinite(out.to_numpy()).all() and out.loc[X.index[0], "y"] == X.loc[X.index[0], "y"]
    assert imputer.estimator.n_neighbors == 3


def test_retrieval_and_planning_only_are_distinct():
    registry = Registry(); rows, summary = retrieval_benchmark(registry)
    assert len(rows) == 30
    assert {row["variant"] for row in summary} == {"A0_full", "A1_no_capability", "M5_capability_rules"}
    operators, llm = operator_benchmark(registry)
    planning = [row for row in operators if row["variant"] == "A9_planning_only"]
    full = [row for row in operators if row["variant"] == "A0_full"]
    assert all(row["planned_tool_calls"] > 0 and row["executed_tool_calls"] == 0 and not row["downstream_available"] for row in planning)
    assert all(row["execution_success"] and row["downstream_available"] for row in full)
    assert llm["status"]["status"] == "not_configured"


def test_lifecycle_variants_are_explicit_and_uncertainty_is_optional():
    variants = {item["variant"] for item in variant_catalog()}
    assert {"A1_no_capability", "A2_no_feature_knowledge", "A3_no_transfer_agent", "A4_no_adaptation_agent", "A5_no_gate", "A6_no_uncertainty", "A7_no_rollback", "A8_rules", "A9_planning_only"}.issubset(variants)
    assert lifecycle_config("A5_no_gate", E5)[1]["gate_mode"] == "disabled"
    assert not lifecycle_config("A7_no_rollback", E5)[1]["rollback_enabled"]
    assert lifecycle_config("A8_rules", E5)[1]["lifecycle_planner"] == "periodic"
    _, cfg = lifecycle_config("A6_no_uncertainty", E5)
    gate = AdmissionGate(cfg)
    evidence = AdmissionEvidence(E5["min_shadow_rows"], .2, .18, .1, .1, None, np.full(E5["min_shadow_rows"], .4))
    assert gate.decide(evidence).accepted
    assert shadow_metrics(np.ones(2), np.ones(2), np.ones(2), None, E5)["candidate_interval_coverage"] is None


class MarkerModel:
    def predict(self, X):
        return np.where(X.latest__a.to_numpy() < .5, .4, 2.0)


def _lifecycle_frame(n=120, start="2020-01-01", target=.42):
    frame = _frame(n); frame["target_time"] = pd.date_range(start, periods=n, freq="h"); frame["origin_time"] = frame.target_time - pd.Timedelta(minutes=60); frame["target"] = target
    for name in ("latest__a", "mean6h__a", "last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"):
        frame[name] = 0.0
    return frame


def test_no_rollback_suppresses_recovery_but_keeps_monitoring(monkeypatch):
    features = ["latest__a", "mean6h__a", "last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"]
    train = _lifecycle_frame(120, "2019-12-01", .42); validation = _lifecycle_frame(120, "2019-12-06", .42); test = _lifecycle_frame(120, "2019-12-11", .4)
    test.loc[20:, "latest__a"] = 1.0
    base = fit_ridge(train[features], train.target.to_numpy(), 1.0); base_pred = base.predict(test[features])
    monkeypatch.setattr(Sandbox, "run", lambda self, function, *args, **kwargs: SandboxResult(True, MarkerModel(), elapsed_seconds=.001))
    drift = {"persistent": np.zeros(len(test), dtype=bool)}; drift["persistent"][:20] = True
    cfg = {**E5, "chunk_rows": 20, "history_window_rows": 120, "shadow_rows": 10, "min_shadow_rows": 10, "min_fit_rows": 20, "monitor_window_chunks": 2, "monitor_min_rows": 10, "rollback_persistence_chunks": 2, "rollback_cooldown_chunks": 2, "proposal_cooldown_chunks": 1, "rollback_enabled": False}
    result = _simulate("S5_gated", train, validation, test, test[features], test.target.to_numpy(), base, base_pred, features, drift, .1, cfg, 0, 42)
    assert result["updates"] == 1 and result["rollback_count"] == 0 and result["rollback_suppressed"] == 1
    assert any(item["action"] == "monitor" for item in result["decisions"])


def test_paired_bootstrap_and_holm_are_deterministic():
    rows = []
    for fold in range(3):
        for block in range(4):
            rows.append({"fold": fold, "block": block, "variant": "A0", "n": 10, "sse": 1.0})
            rows.append({"fold": fold, "block": block, "variant": "A1", "n": 10, "sse": 4.0})
    result = paired_bootstrap(rows, "A0", "A1", 100, 42, 3)
    assert result["delta_rmse"] > 0 and result["ci_low"] > 0 and result["p_value"] < .05
    assert paired_bootstrap(rows, "A0", "A1", 100, 42, 3) == result
    adjusted = holm_adjust([{"component": "x", "p_value": .01}, {"component": "x", "p_value": .04}, {"component": "y", "p_value": .02}], ["component"])
    assert adjusted[0]["p_holm"] == .02 and adjusted[1]["p_holm"] == .04 and adjusted[2]["p_holm"] == .02


def test_report_renders_absent_regime_without_zero(tmp_path):
    from agentic_soft_sensing.reports.phase6_writer import write_phase6_report
    from agentic_soft_sensing.config import load_yaml
    cfg = load_yaml("phase6.yaml")["phase6"]
    result = {"config": {"phase6": cfg}, "common_target_rows": 1, "elapsed_seconds": 1.0, "statistics": [], "variants": [], "retrieval_summary": [], "transfer_summary": [], "transfer": [], "missingness_summary": [], "lifecycle": [], "lifecycle_summary": [], "model_summary": [], "operator_summary": [], "resources": [], "external_readiness": {"status": "blocked", "blockers": []}, "llm": {"status": {"status": "not_configured"}}}
    for lag in cfg["release_lags_minutes"]:
        for budget in cfg["target_label_budgets"]:
            for variant in ("A0_full", "A1_no_capability", "A3_no_transfer_agent", "A8_rules"):
                result["transfer_summary"].append({"release_lag_minutes": lag, "budget_fraction": budget, "variant": variant, "rmse_mean": .1})
        for mechanism in cfg["missing_mechanisms"]:
            for ratio in cfg["missing_ratios"]:
                for variant in ("A0_full", "A2_no_feature_knowledge", "A4_no_adaptation_agent", "A8_rules", "M2_knn"):
                    result["missingness_summary"].append({"release_lag_minutes": lag, "mechanism": mechanism, "ratio": ratio, "variant": variant, "rmse_mean": .1})
        for scenario in cfg["lifecycle_scenarios"]:
            for variant in cfg["lifecycle_variants"]:
                result["lifecycle_summary"].append({"release_lag_minutes": lag, "scenario": scenario, "variant": variant, "rmse_mean": .1, "unsafe_rate_mean": .1, "interval_coverage_mean": .9, "updates_mean": 0, "wrong_update_rate_mean": None, "rollback_count_mean": 0, "rollback_suppressed_mean": 0, "mean_inference_ms_per_row_mean": .1, "mean_adaptation_seconds_per_proposal_mean": None})
        for model in cfg["model_families"]:
            result["model_summary"].append({"release_lag_minutes": lag, "model": model, "axis": "all", "regime": "all", "rmse_mean": .1, "fit_seconds_mean": .1, "mean_inference_ms_per_row_mean": .1})
    for component in ("transfer", "missingness", "model_family", "lifecycle"):
        result["resources"].append({"component": component, "wall_seconds": 1.0, "cpu_seconds": 1.0, "peak_rss_mb": 1.0})
    path = tmp_path / "PHASE6_REPORT.md"
    write_phase6_report(path, result)
    report = path.read_text()
    assert "| 0 | latest__Th | — | — | — |" in report
    assert "0/latest__Th/high" in report
    assert "不是零误差" in report
