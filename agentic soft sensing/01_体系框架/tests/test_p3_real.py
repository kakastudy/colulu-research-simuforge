import copy

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.system.contracts import DomainContract, Scenario
from agentic_soft_sensing.system.real_data import RealData, released_before, split_real_frame
from agentic_soft_sensing.system.real_tools import RealResources, RealTools
from agentic_soft_sensing.system.tools import OffsetModel
from agentic_soft_sensing.system.workflow import SystemWorkflow


GROUPS = ["g1", "g2", "g3"]
FEATURES = [f"{prefix}{group}" for prefix in ("latest__", "mean6h__") for group in GROUPS] + ["last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"]


def _configs():
    e2 = load_yaml("phase2.yaml")["phase2"]
    e3 = {**load_yaml("phase3.yaml")["phase3"], "subset_sizes": [1, 2], "fixed_subset_size": 2, "critical_group_count": 1, "importance_permutations": 1, "knn_reference_rows": 64, "mice_max_iter": 1, "mice_n_nearest_features": 2, "minimum_state_rows": 5}
    e4 = {**load_yaml("phase4.yaml")["phase4"], "feature_top_k": 2, "uncertainty_ensemble_fractions": [0.6, 1.0], "diagnosis_window_rows": 4, "diagnosis_persistence_rows": 2}
    e5 = {**load_yaml("phase5.yaml")["phase5"], "chunk_rows": 20, "history_window_rows": 120, "min_fit_rows": 20, "monitor_window_chunks": 2, "monitor_min_rows": 10, "rollback_persistence_chunks": 2, "min_shadow_rows": 10}
    real = {"calibration_scenarios": [{"mechanism": "mcar", "ratio": 0.20, "seed": 42}], "diagnosis_trigger_fraction": 0.02, "e5_selection_min_improvement": 0.02}
    return {"e2": e2, "e3": e3, "e4": e4, "e5": e5, "real": real}


def _frames(lag=120):
    rng = np.random.default_rng(2026); n = 480
    raw = rng.normal(size=(n, len(GROUPS))); y = 0.5 + raw[:, 0] * 0.18 - raw[:, 1] * 0.10 + rng.normal(0, 0.03, n)
    times = pd.date_range("2024-01-01", periods=n, freq="10min")
    frame = pd.DataFrame({"target_time": times, "origin_time": times - pd.Timedelta(minutes=60), "target": y})
    for i, group in enumerate(GROUPS):
        frame[f"latest__{group}"] = raw[:, i]; frame[f"mean6h__{group}"] = raw[:, i] * 0.8
    shift = int(np.ceil((lag + 60) / 10))
    frame["last_si"] = np.r_[np.full(shift, 0.5), y[:-shift]]
    frame["si_mean_3"] = pd.Series(frame.last_si).rolling(3, min_periods=1).mean()
    frame["si_age_minutes"] = 10.0 * shift; frame["released_label_count_24h"] = 20.0; frame["sensor_age_minutes"] = 0.0
    return {name: frame.iloc[start:end].reset_index(drop=True).copy() for name, start, end in (("train", 0, 240), ("validation", 240, 320), ("shadow", 320, 380), ("test", 380, 480))}


def _domain():
    return DomainContract("mini_real", "fixture_process", "mini_asset", "target", "percent", 60, tuple(FEATURES), {name: "percent" if name in ("last_si", "si_mean_3") else "unit" for name in FEATURES}, {name: name for name in FEATURES}, ("last_si", "si_mean_3"), (0.0, 5.0), "single_device_time_split_fixture", "any", None)


def _scenario():
    return Scenario.from_config({"id": "mini", "drift": False, "missing": "none", "candidate_bias": 0.0, "shadow_labels_available": True})


@pytest.fixture(scope="module")
def configs():
    return _configs()


@pytest.fixture(scope="module")
def resources(configs):
    frames = _frames(); return RealResources(frames["train"], frames["validation"], FEATURES, 120, configs["e2"], configs["e3"], configs["e4"], configs["real"]["calibration_scenarios"])


def _tools(configs, resources, frames=None, shadow_labels=True):
    frames = frames or _frames(); data = RealData(frames, FEATURES, 120, shadow_labels); domain = _domain(); scenario = _scenario(); policy = {**configs["e5"], "physical_min": 0.0, "physical_max": 5.0}
    return RealTools(domain, scenario, data, policy, resources, configs, 42), data


def test_real_tools_reuse_e2_e3_e4_e5(configs, resources):
    tools, data = _tools(configs, resources)
    diagnosis = tools.diagnose(); assert diagnosis["method"].startswith("E4_D3") and not diagnosis["shadow_labels_used"] and diagnosis["uncertainty_global_q"] > 0
    adaptation = tools.adapt(); assert adaptation["action"] == "none" and adaptation["evidence"]["calibration_method"].startswith("validation_calibrated")
    tools.fit_candidate(); assert tools.transfer_info["e2_selected_strategy"] in ("T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral")
    assert tools.transfer_info["e5_internal_rmse"] is not None and tools.transfer_info["fit_split"] == "validation_released_before_shadow_origin"
    if tools.transfer_info["e2_selected_strategy"] == "T1_direct": assert tools.transfer_info["selected_candidate"] == "E5_refit" and tools.transfer_info["e5_final_fit"]
    assert tools.target_budget == int(released_before(data.frames["validation"], data.frames["shadow"].origin_time.iloc[0], 120).sum())
    shadow = tools.shadow(); assert shadow["released_rows"] == int(released_before(data.frames["shadow"], data.frames["test"].origin_time.iloc[0], 120).sum())
    assert shadow["rows"] <= shadow["released_rows"] and shadow["interval_q"] > 0
    operators = {call["operator"] for call in tools.calls}; assert {"op.capability_agent_transfer_selection", "op.lifecycle_planning", "op.shadow_evaluation", "op.residual_monitor"} <= operators
    if tools.transfer_info["e2_selected_strategy"] == "T2_fine_tune": assert "op.parameter_residual_ridge" in operators


def test_shadow_unreleased_labels_cannot_change_metrics(configs, resources):
    a = _frames(); b = copy.deepcopy(a); boundary = b["test"].origin_time.iloc[0]
    released = released_before(b["shadow"], boundary, 120); assert released.any() and not released.all()
    b["shadow"].loc[~released, "target"] += 1000
    first, _ = _tools(configs, resources, a); second, _ = _tools(configs, resources, b)
    first.candidate = first.stable; second.candidate = second.stable
    x = first.shadow(); y = second.shadow()
    assert x["rows"] == y["rows"] and x["current_rmse"] == y["current_rmse"] and x["candidate_rmse"] == y["candidate_rmse"]


def test_runtime_gate_is_injected_and_shadow_measures_only_candidate_inference(configs, resources):
    tools, _ = _tools(configs, resources)
    tools.candidate = tools.stable
    tools.runtime_policy = {"enabled": True, "warmup_repeats": 1, "measurement_repeats": 3, "max_candidate_inference_ms_per_row": 5, "max_candidate_cpu_ms_per_row": 5, "max_process_rss_mb": 2048}
    original = tools._predict
    calls = []
    def tracked(model, X):
        calls.append(len(X)); return original(model, X)
    tools._predict = tracked
    shadow = tools.shadow()
    assert shadow["runtime"]["warmup_repeats"] == 1 and shadow["runtime"]["measurement_repeats"] == 3
    assert len(calls) == 6 and calls[-4:] == [len(tools.data.shadow_X)] * 4
    assert shadow["runtime"]["scope"].startswith("cached E3 plan and candidate inference")
    assert shadow["runtime"]["candidate_inference_ms_per_row"] >= 0
    shadow["runtime"] = None
    assert "runtime_evidence_missing" in tools.gate(shadow).reasons


def test_unavailable_shadow_labels_fail_closed(configs, resources):
    tools, _ = _tools(configs, resources, shadow_labels=False); tools.candidate = tools.stable
    evidence = tools.shadow(); gate = tools.gate(evidence)
    assert not evidence["labels_available"] and evidence["rows"] == 0 and len(evidence["candidate_predictions"]) == 0
    assert not gate.accepted and "invalid_rmse" in gate.reasons
    from agentic_soft_sensing.system.roles import EvaluationRole
    role, _ = EvaluationRole().run(tools); assert not role.evidence["finite"]


def test_monitor_uses_only_released_test_labels(configs, resources):
    a = _frames(); b = copy.deepcopy(a); b["test"].loc[80:, "target"] += 1000
    first, _ = _tools(configs, resources, a); second, _ = _tools(configs, resources, b)
    first.candidate = OffsetModel(first.stable, 0.2); second.candidate = OffsetModel(second.stable, 0.2)
    x = first.monitor(); y = second.monitor()
    assert x["windows"] == y["windows"] and x["rollback_chunk"] == y["rollback_chunk"] and np.array_equal(x["predictions"], y["predictions"])
    for window in x["windows"]:
        if window.get("released_end", 0):
            origin = pd.Timestamp(window["origin"]); end = window["released_end"]
            assert a["test"].target_time.iloc[end - 1] + pd.Timedelta(minutes=120) <= origin


def test_e3_missing_planner_and_row_rejection_are_real(configs, resources):
    frames = _frames(); group = resources.critical[0]
    for name in ("shadow", "test"):
        frames[name][f"latest__{group}"] = np.nan; frames[name][f"mean6h__{group}"] = np.nan
    tools, _ = _tools(configs, resources, frames); result = tools.adapt()
    assert result["action"] == "e3_adaptive_planner" and result["evidence"]["missing_fraction_by_group"][group] == 1.0
    assert {"op.dynamic_feature_subset", "op.risk_rejection", "op.knn_imputation", "op.mice_imputation"} <= set(result["tool_calls"])
    assert {"op.dynamic_feature_subset", "op.risk_rejection", "op.knn_imputation", "op.mice_imputation"} <= {call["operator"] for call in tools.calls}
    pred = tools.predict(tools.stable, tools.data.shadow_X); plan = tools._e3_plan(tools.data.shadow_X)
    assert np.array_equal(np.isnan(pred), ~plan["accepted"])
    assert tools.test_evidence()["mask_sha256"]


def test_workflow_accepts_real_provider_without_synthetic_expected_action(configs, resources):
    tools, data = _tools(configs, resources)
    result = SystemWorkflow().run(tools.domain, tools.scenario, data, tools.policy, tools=tools)
    assert result["evidence_kind"] == "single_device_time_split_fixture" and result["task_success"] is None
    assert {"model_understanding", "diagnosis", "adaptation", "lifecycle"} <= {role["role"] for role in result["roles"]}
    assert result["prediction_available"] and len(result["test_predictions"]) == len(data.test_y)


def test_real_split_is_four_way_disjoint():
    frame = pd.concat(_frames().values(), ignore_index=True)
    splits = split_real_frame(frame, {"train_fraction": .50, "validation_fraction": .20, "shadow_fraction": .10, "test_fraction": .20})
    assert list(splits) == ["train", "validation", "shadow", "test"]
    assert all(splits[left].target_time.max() < splits[right].target_time.min() for left, right in (("train", "validation"), ("validation", "shadow"), ("shadow", "test")))
