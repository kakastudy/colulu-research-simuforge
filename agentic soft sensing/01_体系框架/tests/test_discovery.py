import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.data.features import build_mendeley_features
from agentic_soft_sensing.data.loaders import DatasetBundle
from agentic_soft_sensing.discovery.contracts import Budget, Hypothesis, TransferContract
from agentic_soft_sensing.discovery.diagnosis import diagnose_synthetic
from agentic_soft_sensing.discovery.experiments import _select, build_feature_sets
from agentic_soft_sensing.discovery.features import DYNAMIC_LABEL, PROCESS_FEATURES, build_dynamic_features, operator_registry, rank_features
from agentic_soft_sensing.discovery.models import feature_trial_specs, fixed_specs, model_trial_specs
from agentic_soft_sensing.discovery.runtime import simulate_routing, simulate_runtime
from agentic_soft_sensing.discovery.simulation import SCENARIOS, simulate_known_truth, simulate_process
from agentic_soft_sensing.discovery.synthetic_experiments import run_e1, run_e4, run_e8
from agentic_soft_sensing.discovery.transfer import run_transfer_simulation, transfer_decision
from agentic_soft_sensing.discovery.workflow import DiscoveryWorkflow, LLMHypothesisPlanner, RuleHypothesisPlanner, enforce_budget, independent_gate


def _bundle():
    start = pd.Timestamp("2020-01-01")
    process = pd.DataFrame({"dt": [start + pd.Timedelta(hours=i) for i in range(24)], "x": list(range(24))})
    labels = pd.DataFrame({"dt": [start + pd.Timedelta(minutes=30 + 60 * i) for i in range(23)], "Si": list(range(23))})
    symbols = pd.DataFrame({"symbol": ["x", "Si", "dt"], "description": ["sensor x, %", "Si content, %", "date and time"]})
    return DatasetBundle("mendeley_blast_furnace", process, labels, symbols, {}, {}, None, None, None, None)


def test_dynamic_features_are_causal_and_release_aware():
    bundle = _bundle(); base = build_mendeley_features(bundle, horizon_minutes=60, label_release_lag_minutes=120)
    dynamic = build_dynamic_features(bundle, base, {"lag_hours": [1, 3, 6], "window_hours": [3, 12], "max_staleness_hours": 2})
    idx = base.frame.index[base.frame.target_time == pd.Timestamp("2020-01-01 08:30")][0]
    assert dynamic.loc[idx, "lag1h__x"] == 6
    assert dynamic.loc[idx, "mean3h__x"] == 6
    assert dynamic.loc[idx, "diff1h__x"] == 1
    assert dynamic.loc[idx, "si_lag2"] == 4
    bundle.process.loc[bundle.process.dt >= pd.Timestamp("2020-01-01 09:00"), "x"] = 999
    bundle.labels.loc[bundle.labels.dt >= pd.Timestamp("2020-01-01 09:30"), "Si"] = 999
    changed = build_dynamic_features(bundle, base, {"lag_hours": [1, 3, 6], "window_hours": [3, 12], "max_staleness_hours": 2})
    assert changed.loc[idx, "lag1h__x"] == dynamic.loc[idx, "lag1h__x"]
    assert changed.loc[idx, "si_lag2"] == dynamic.loc[idx, "si_lag2"]


def test_feature_registry_versions_units_and_dependencies():
    bundle = _bundle(); names = ["latest__x", "mean6h__x", "lag3h__x", "mean12h__x", "si_lag2", "pressure_balance_residual"]
    registry = operator_registry(bundle, names)
    assert registry["features"]["latest__x"]["operator"] == "op.base_latest"
    assert registry["features"]["lag3h__x"]["unit"] == "percent"
    assert registry["features"]["si_lag2"]["unit"] == "percent"
    assert registry["operators"]["op.sensor_lag"]["version"] == "2.0.0"
    assert registry["operators"]["op.pressure_balance"]["dependencies"] == ["dP", "dPu", "dPl"]


def test_feature_set_budget_and_uniqueness():
    base = [f"base_{i}" for i in range(59)]; dynamic = [*DYNAMIC_LABEL, *PROCESS_FEATURES, "lag3h__Th", "lag6h__Th"]
    ranked = [{"feature": n, "abs_correlation": .5} for n in dynamic]
    hypotheses = [{"feature_groups": ["label_history", "sensor_lag", "process"]}]
    sets = build_feature_sets(base, dynamic, ranked, hypotheses, {"top_k": 12, "manual_sensors": ["Th"]}, Budget(max_feature_count=70))
    assert len(sets["agent_union"]) <= 70 and len(sets["agent_union"]) == len(set(sets["agent_union"]))
    assert sets["base"] == base


def test_ranking_is_training_only_and_filters_constant():
    train = pd.DataFrame({"target": np.arange(100), "good": np.arange(100), "constant": np.ones(100)})
    result = rank_features(train, ["good", "constant"])
    assert [r["feature"] for r in result] == ["good"]


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_synthetic_known_truth_diagnosis_holdout(scenario):
    generated = simulate_known_truth(n=1400, seed=101, scenario=scenario)
    frame = generated["frame"]; dev = frame[frame.split.isin(["train", "validation"])]
    result = diagnose_synthetic(dev, generated["available_features"])
    assert result["primary_cause"] == generated["truth"]["known_cause"]


def test_e1_intervention_improves_hidden_lag_but_not_label_noise():
    result = run_e1([101], 1400); rows = {r["scenario"]: r for r in result["rows"]}
    assert rows["lag_hidden"]["intervention"]["test"]["rmse"] < rows["lag_hidden"]["baseline"]["test"]["rmse"]
    assert rows["label_noise"]["intervention"]["test"]["rmse"] == rows["label_noise"]["baseline"]["test"]["rmse"]


def test_process_graybox_is_oracle_not_industrial_claim():
    result = run_e4([101], 1000)["rows"][0]
    assert result["graybox_known_equation"]["known_equation"]
    assert result["process_feature"]["test"]["rmse"] < result["raw_current"]["test"]["rmse"]


def test_e8_fixed_rules_can_tie_agent():
    row = run_e8([101], 1000)["rows"][0]
    assert row["A0_full_agent"]["test"]["rmse"] == row["A8_fixed_rules"]["test"]["rmse"]
    assert row["A1_no_diagnosis"]["test"]["rmse"] > row["A0_full_agent"]["test"]["rmse"]


def test_e8_process_transfer_and_gate_ablation():
    row = run_e8([101], 1000)["rows"][0]
    assert np.isfinite(row["A4_full_process_knowledge"]["test"]["rmse"])
    assert np.isfinite(row["A4_no_process_knowledge"]["test"]["rmse"])
    assert row["A4_full_process_knowledge"]["features"] != row["A4_no_process_knowledge"]["features"]
    assert row["A6_full_transfer_planning"]["test"]["rmse"] < row["A6_no_transfer_planning"]["test"]["rmse"]
    assert row["A5_no_validator_sandbox"]["unsafe_action_rate"] == 1.0
    assert row["A5_no_validator_sandbox"]["full_gate_decision"] == "keep_baseline"
    assert row["A5_no_validator_sandbox"]["deployment_allowed"] is False


def test_transfer_hierarchy_and_safety():
    required = ["x", "y"]; units = {"x": "percent", "y": "degC"}
    base = {"asset_id": "A", "process": "P", "target_unit": "percent", "horizon_minutes": 60, "available_features": ("x", "y"), "feature_units": units, "same_asset": True, "same_process": True}
    assert transfer_decision(required, units, TransferContract(**base))["action"] == "direct_transfer"
    assert transfer_decision(required, units, TransferContract(**{**base, "available_features": ("x",), "imputable_features": ("y",)}))["action"] == "input_adaptation"
    assert transfer_decision(required, units, TransferContract(**{**base, "available_features": ("x",), "reconstructable_features": ("y",)}))["action"] == "feature_reconstruction"
    assert transfer_decision(required, units, TransferContract(**{**base, "available_features": ("x",), "target_labels": 200}))["action"] == "model_adaptation"
    assert transfer_decision(required, units, TransferContract(**{**base, "available_features": (), "target_labels": 500}))["action"] == "model_reconstruction"
    assert transfer_decision(required, units, TransferContract(**{**base, "feature_units": {"x": "ppm", "y": "degC"}}))["action"] == "reject_fallback"
    assert transfer_decision(required, units, TransferContract(**{**base, "same_asset": False, "cross_asset_authorized": False}))["action"] == "reject_fallback"


def test_transfer_simulation_is_controlled_and_reports_negative_transfer():
    result = run_transfer_simulation(101)
    assert result["scope"].startswith("synthetic")
    assert result["metrics"]["shift_adapted"]["rmse"] < result["metrics"]["shift_direct"]["rmse"]
    assert "negative_transfer" in result


def test_runtime_rollback_is_causal_and_after_label_delay():
    result = simulate_runtime(900, 101, 3)
    assert result["event"]["rollback_success"]
    assert result["event"]["rollback_at"] >= result["event_start"] + 3
    assert result["event"]["detection_delay_rows"] >= 3


def test_dynamic_routing_is_controlled_and_not_field_evidence():
    result = simulate_routing(1200, 101)
    assert result["scope"].startswith("synthetic")
    assert result["metrics"]["dynamic_router"]["rmse"] < result["metrics"]["global"]["rmse"]


def test_budget_caps_search_and_rejects_invalid_values():
    assert len(enforce_budget(list(range(20)), Budget(max_model_trials=3))) == 3
    with pytest.raises(ValueError): Budget(max_model_trials=0)


def test_selection_uses_validation_only_and_strongest_fixed_fallback():
    def row(cid, val, test, features=1):
        return {"spec": {"id": cid}, "seed": 42, "feature_count": features, "validation": {"rmse": val, "r2": .5}, "test": {"rmse": test, "r2": .5}}
    results = {"fixed_pls": [row("fixed_pls", .2, .1)], "fixed_rf": [row("fixed_rf", .15, .3)], "candidate": [row("candidate", .1495, .9)]}
    selected = _select(["candidate"], results, "fixed_rf", .005)
    assert selected["selected_id"] == "fixed_rf"
    assert selected["best_id"] == "candidate"


def test_independent_gate_cannot_be_disabled_and_rejects_bad_output():
    baseline = {"validation": {"rmse": .2}}
    good = {"validation": {"rmse": .18}, "validation_predictions": np.full(100, .4)}
    cfg = {"min_rows": 100, "min_validation_improvement": .005, "physical_min": 0, "physical_max": 5}
    assert independent_gate(good, baseline, cfg)["decision"] == "shadow_only"
    assert independent_gate({**good, "validation_predictions": np.full(100, np.nan)}, baseline, cfg)["decision"] == "keep_baseline"
    assert independent_gate({**good, "validation_predictions": np.full(100, 6)}, baseline, cfg)["decision"] == "keep_baseline"


def test_local_and_langgraph_role_parity_and_mandatory_validator():
    roles = {"data_intelligence": lambda p: {"x": p.get("x", 0) + 1}, "independent_validator": lambda p: {"gate": "ok"}}
    local = DiscoveryWorkflow(roles, "local", ("data_intelligence", "independent_validator")).run({"x": 1})
    assert local["x"] == 2 and local["gate"] == "ok"
    if importlib.util.find_spec("langgraph"):
        graph = DiscoveryWorkflow(roles, "langgraph", ("data_intelligence", "independent_validator")).run({"x": 1})
        assert graph["x"] == local["x"] and graph["gate"] == local["gate"]
    with pytest.raises(ValueError): DiscoveryWorkflow({"data_intelligence": lambda p: {}}, "local")


def test_workflow_failure_still_runs_independent_validator():
    def fail(p): raise RuntimeError("tool failed")
    roles = {"data_intelligence": fail, "independent_validator": lambda p: {"gate": "keep"}}
    result = DiscoveryWorkflow(roles, "local", ("data_intelligence", "independent_validator")).run({})
    assert result["error"]["node"] == "data_intelligence" and result["gate"] == "keep"


def test_llm_hypothesis_planner_sanitizes_and_falls_back():
    class Client:
        def __init__(self, text): self.text = text; self.prompts = []
        def __call__(self, prompt): self.prompts.append(prompt); return self.text
    diagnostics = {"hypotheses": [{"id": "H_sensor_lag", "rationale": "lag", "feature_groups": ["sensor_lag"], "model_hints": ["ridge"]}], "warnings": [], "raw_rows": [{"private": 123}]}
    client = Client('{"hypothesis_ids":["H_sensor_lag"],"feature_groups":["sensor_lag"],"model_hints":["ridge"]}')
    plan = LLMHypothesisPlanner(client).propose(diagnostics)
    assert plan[0].source == "llm" and "private" not in client.prompts[0] and "123" not in client.prompts[0]
    bad = Client('{"hypothesis_ids":["H_fake"],"feature_groups":[],"model_hints":[]}')
    fallback = LLMHypothesisPlanner(bad).propose(diagnostics)
    assert fallback[0].source == "rules"


def test_candidate_budget_is_bounded_and_fixed_baselines_retained():
    sets = {k: [] for k in ("base", "manual", "label_history", "sensor_lag", "sensor_rolling", "process", "agent_union")}
    specs = feature_trial_specs(sets) + model_trial_specs(sets)
    assert len(specs) == 14
    assert [s.id for s in fixed_specs()] == ["fixed_persistence", "fixed_ridge", "fixed_pls", "fixed_rf"]
