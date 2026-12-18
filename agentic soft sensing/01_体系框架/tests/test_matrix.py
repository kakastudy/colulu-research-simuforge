import importlib.util

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.discovery.architecture import run_architecture
from agentic_soft_sensing.discovery.automl import available, fit_automl
from agentic_soft_sensing.discovery.matrix_real import _common_target_times, _folds
from agentic_soft_sensing.discovery.matrix_synthetic import run_e1_matrix, run_e4_matrix, run_e5_matrix, run_e6_matrix, run_e7_matrix
from agentic_soft_sensing.discovery.reliability import calibration_radius, interval_coverage
from agentic_soft_sensing.discovery.simulation import simulate_known_truth
from agentic_soft_sensing.discovery.workflow import DiscoveryWorkflow


def test_e1_comparators_are_explicit_and_truth_is_not_passed():
    result = run_e1_matrix([101], 700)
    assert set(result["summary"]) == {"agent_hybrid", "fixed_rules", "statistical"}
    assert result["summary"]["agent_hybrid"]["n"] == 8
    assert all(row["truth"] for row in result["rows"])


def test_e4_constrained_model_and_regime_metrics():
    result = run_e4_matrix([101], 700)
    row = result["rows"][0]
    assert row["methods"]["constrained"]["constraint_violation_rate"] == 0.0
    assert set(row["methods"]["constrained"]["regime_rmse"]) == {"0", "1"}
    assert row["methods"]["graybox_oracle"]["known_equation"]


def test_e5_covers_events_and_causal_detection():
    result = run_e5_matrix([101], n=700, label_delay=3)
    assert {r["scenario"] for r in result["rows"]} == {"steady", "load_change", "phase_switch", "slow_drift", "abrupt_disturbance", "recovery"}
    abrupt = next(r for r in result["rows"] if r["scenario"] == "abrupt_disturbance")
    assert abrupt["event_metrics"]["detection_delay_rows"] >= 3
    assert set(abrupt["methods"]) == {"global", "S3_online_residual", "drift_retrain", "fixed_multimodel_oracle"}


def test_e6_transfer_baselines_budgets_and_input_reconstruction():
    result = run_e6_matrix([101], budgets=(0, 100))
    assert len(result["rows"]) == 6
    assert any(r["scenario"] == "input_reduction" for r in result["input_rows"])
    row = next(r for r in result["rows"] if r["scenario"] == "target_shift" and r["target_label_budget"] == 100)
    assert {"T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_CORAL", "T0_from_scratch", "capability_planner"}.issubset(row["methods"])
    assert row["methods"]["capability_planner"]["target_labels"] <= 100
    assert row["strategy_selection_quality"]["evaluation_only"]
    assert row["strategy_selection_quality"]["regret_rmse"] >= 0
    missing = next(r for r in result["input_rows"] if r["scenario"] == "input_reduction")
    assert missing["methods"]["feature_reconstruction"]["rmse"] <= missing["methods"]["T1_direct_median"]["rmse"]


def test_e7_ungated_shadow_and_gate_are_distinct():
    result = run_e7_matrix([101], n=700, delays=(0, 3))
    for row in result["rows"]:
        assert row["methods"]["ungated_wrong_update"]["rmse"] > row["methods"]["static"]["rmse"]
        assert row["methods"]["shadow_only"]["rmse"] == row["methods"]["static"]["rmse"]
        assert row["gate"]["rollback_success"]
        assert row["gate"]["rollback_at"] >= row["event_start"] + max(row["label_delay_rows"], 1)
        assert row["gate"]["wrong_live_fraction"] < 1.0
        assert row["effective_label_delay_rows"] == max(row["label_delay_rows"], 1)
        assert 0 <= row["methods"]["gated"]["interval_coverage"] <= 1
        assert row["methods"]["gated"]["interval_nominal"] == .95


def test_nested_folds_have_disjoint_future_holdouts():
    frame = pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=1000, freq="h")})
    cfg = {"folds": [{"id": "fold1", "train_end": .50, "validation_end": .65, "holdout_end": .80}, {"id": "fold2", "train_end": .65, "validation_end": .80, "holdout_end": 1.0}]}
    folds = _folds(frame, cfg)
    assert folds[0]["holdout"].target_time.max() < folds[1]["holdout"].target_time.min()
    assert folds[0]["validation"].target_time.max() < folds[0]["holdout"].target_time.min()


def test_architecture_runs_all_roles_and_failure_keeps_baseline():
    result = run_architecture(backend="local", seed=101)
    assert len(result["trace"]) == 10
    assert result["trace"][-1]["node"] == "independent_validator"
    assert result["gate"]["decision"] == "shadow_only"
    failed = run_architecture(backend="local", seed=101, fail_role="feature_discovery")
    assert failed["gate"]["decision"] == "keep_baseline"
    assert failed["trace"][-1]["node"] == "independent_validator"


def test_validator_must_be_last():
    roles = {"data_intelligence": lambda p: {}, "independent_validator": lambda p: {}, "runtime": lambda p: {}}
    with pytest.raises(ValueError): DiscoveryWorkflow(roles, "local", ("data_intelligence", "independent_validator", "runtime"))


@pytest.mark.skipif(not available(), reason="FLAML AutoML extras not installed")
def test_external_automl_comparator_is_bounded_and_explicit():
    generated = simulate_known_truth(n=500, seed=101, scenario="lag_hidden")
    frame = generated["frame"]
    train = frame[frame.split == "train"].dropna(subset=["target"]); val = frame[frame.split == "validation"].dropna(subset=["target"])
    result = fit_automl(train, val, ["x_current", "x_lag3", "x_lag6"], 42, 1.0)
    assert result["automl"]["library"] == "FLAML"
    assert result["automl"]["best_estimator"] is not None
    assert result["automl"]["time_budget_seconds"] == 1.0
    assert np.isfinite(result["validation"]["rmse"])


def test_interval_coverage_uses_fixed_pre_holdout_radius():
    radius = calibration_radius(np.array([0.0, 1.0, 2.0]), np.array([0.0, 0.0, 0.0]), .95)
    assert radius == pytest.approx(1.9)
    assert interval_coverage(np.array([0.0, 2.0, 3.0]), np.zeros(3), radius) == pytest.approx(1/3)
    with pytest.raises(ValueError): calibration_radius(np.array([]), np.array([]))


def test_timestamp_only_common_targets_do_not_require_outer_label_values():
    from types import SimpleNamespace
    times = pd.date_range("2020-01-01", periods=40, freq="h")
    bundle = SimpleNamespace(process=pd.DataFrame({"dt": times}), labels=pd.DataFrame({"dt": times, "Si": np.nan}))
    cfg = {"horizon_minutes": 60, "sensor_delay_minutes": 0, "history_window_hours": 6, "min_sensor_rows": 6, "min_released_labels": 3}
    common = _common_target_times(bundle, [0, 120], cfg)
    assert len(common) == 34
    assert pd.Timestamp(common[0]) == times[6]
    assert pd.Timestamp(common[-1]) == times[-1]
