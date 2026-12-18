import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.agentic.performance import bootstrap_rmse, score
from agentic_soft_sensing.agentic.real_benchmark import _prediction_frame, _write_predictions
from agentic_soft_sensing.lifecycle.admission import AdmissionEvidence, AdmissionGate
from agentic_soft_sensing.lifecycle.runtime import measure_inference


def test_performance_score_retains_rejections_and_physical_violations():
    result = score([0.4, 0.5, 0.6, 0.7], [0.4, 0.5, np.nan, -0.1])
    assert result["n"] == 3 and result["n_total"] == 4 and result["availability"] == .75
    assert result["physical_violation_count"] == 1 and result["physical_violation_rate"] == pytest.approx(1/3)
    assert result["unsafe_rate"] == pytest.approx(1/3) and result["bias"] == pytest.approx(-.8/3)


def test_prediction_export_keeps_selected_alias_and_rejects_duplicate_keys(tmp_path):
    frame = pd.DataFrame({"target_time": pd.date_range("2024-01-01", periods=2, freq="h"), "origin_time": pd.date_range("2023-12-31 23:00", periods=2, freq="h"), "target": [.4, .5]})
    metadata = {"release_lag_minutes": 0, "fold": 2, "budget_fraction": .1, "seed": 42}
    first = _prediction_frame(frame, metadata, {"T1_direct": np.array([.4,.5]), "grid": np.array([.4,.5])}, ("T1_direct",), ["grid"])
    path = tmp_path / "rows.csv.gz"
    result = _write_predictions(path, [first], "grid", ("T1_direct",))
    assert result["rows"] == 2 and result["selected_grid_variant"] == "grid"
    read = pd.read_csv(path); assert read.A0_optimized.tolist() == [.4,.5] and "grid" not in read
    assert _write_predictions(path, [first], "grid", ("T1_direct",))["rows"] == 2
    with pytest.raises(ValueError, match="Duplicate"):
        _write_predictions(path, [first, first.copy()], "grid", ("T1_direct",))


def test_bootstrap_paired_zero_difference_is_not_significant():
    dates = pd.date_range("2024-01-01", periods=35, freq="D")
    frame = pd.DataFrame({"target_time": dates, "y_true": np.linspace(.3,.8,len(dates)), "variant": np.linspace(.3,.8,len(dates)), "baseline": np.linspace(.3,.8,len(dates))})
    frame["variant"] += .05; frame["baseline"] += .05
    result = bootstrap_rmse(frame, "variant", "baseline", resamples=100)
    assert result["status"] == "ok" and result["n_blocks"] == 5
    assert result["delta_rmse"] == 0 and result["ci_low"] == 0 and result["ci_high"] == 0 and result["p_value"] == 1.0


def test_runtime_measurement_repeats_and_gate_fails_closed_without_evidence():
    calls = []
    measured = measure_inference(lambda: calls.append(1), 10, 1, 3)
    assert len(calls) == 4 and measured["warmup_repeats"] == 1 and measured["measurement_repeats"] == 3
    assert measured["candidate_inference_ms_per_row"] >= 0 and measured["candidate_cpu_ms_per_row"] >= 0
    cfg = {"min_shadow_rows": 2, "physical_min": 0, "physical_max": 5, "min_improvement": .02, "max_risk_increase": .01, "max_unsafe_rate": .2, "require_interval_coverage": False, "max_input_missing_fraction": .5, "require_runtime_evidence": True, "max_candidate_inference_ms_per_row": 5, "max_candidate_cpu_ms_per_row": 5, "max_process_rss_mb": 2048}
    ev = AdmissionEvidence(2, .2, .1, .1, .05, .9, np.array([.4,.5]))
    assert "runtime_evidence_missing" in AdmissionGate(cfg).decide(ev).reasons
    ev.runtime = {"candidate_inference_ms_per_row": 1, "candidate_cpu_ms_per_row": 1, "process_rss_mb": 100}
    assert AdmissionGate(cfg).decide(ev).accepted
    ev.runtime = {"candidate_inference_ms_per_row": 6, "candidate_cpu_ms_per_row": 6, "process_rss_mb": 3000}
    reasons = AdmissionGate(cfg).decide(ev).reasons
    assert {"candidate_inference_latency_exceeded", "candidate_cpu_exceeded", "process_rss_exceeded"} <= set(reasons)
    ev.runtime = {"candidate_inference_ms_per_row": "invalid", "candidate_cpu_ms_per_row": float("nan"), "process_rss_mb": -1}
    assert not AdmissionGate(cfg).decide(ev).accepted
    assert len(AdmissionGate(cfg).decide(ev).reasons) == 3


def test_runtime_rejects_invalid_measurement_parameters():
    with pytest.raises(ValueError): measure_inference(lambda: None, 0)
    with pytest.raises(ValueError): measure_inference(lambda: None, 1, -1, 3)
    with pytest.raises(ValueError): measure_inference(lambda: None, 1, 1, 0)
