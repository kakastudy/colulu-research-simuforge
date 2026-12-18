import json

import numpy as np
import pandas as pd
import pytest

from agentic_soft_sensing.agentic.contracts import AblationConfig, AgentPlan, TaskRequest
from agentic_soft_sensing.agentic.feedback import missing_grid_name, optimize_from_development, optimize_real_from_development, transfer_grid_name
from agentic_soft_sensing.agentic.planner import HybridPlanner, LLMPlanner, RulePlanner
from agentic_soft_sensing.agentic.policies import conservative_e3_policy, conservative_missing_policy, conservative_transfer
from agentic_soft_sensing.agentic.workflow import AgenticWorkflow
from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.contracts import TaskSpec
from agentic_soft_sensing.registry import Registry
from agentic_soft_sensing.system.contracts import DomainContract, Scenario
from agentic_soft_sensing.system.roles import model_manifest
from agentic_soft_sensing.system.tools import synthetic_data


CFG = load_yaml("p3.yaml")["p3"]


def fixture(scenario_id="clean", seed=42):
    domain_cfg = CFG["domains"][0]
    scenario_cfg = next(item for item in CFG["scenarios"] if item["id"] == scenario_id)
    domain = DomainContract.from_config(domain_cfg); scenario = Scenario.from_config(scenario_cfg)
    return domain, scenario, synthetic_data(domain, domain_cfg, scenario, CFG["data"], CFG["policy"], seed)


def run(scenario_id, variant="A0_full", planner=None, policy=None):
    domain, scenario, data = fixture(scenario_id)
    return AgenticWorkflow(planner, variant, optimized_policy=policy).run(domain, scenario, data, CFG["policy"])


class FakeClient:
    def __init__(self, text):
        self.text = text; self.prompts = []; self.last_attempts = 1; self.last_usage = {"total_tokens": 3}; self.last_response_model = "fixture"

    def __call__(self, prompt):
        self.prompts.append(prompt); return self.text


def test_task_payload_is_allowlisted_and_real_observations_are_never_sent():
    synthetic = TaskRequest("synthetic", drift="yes", missing="critical", target_labels="yes")
    assert synthetic.payload() == {"data_origin": "synthetic", "objective": "safe_soft_sensing_orchestration", "drift": "yes", "missing": "critical", "target_labels": "yes"}
    real = TaskRequest("real", drift="yes", missing="critical", target_labels="yes", feedback_code="tool_failed")
    assert real.payload() == {"data_origin": "real", "objective": "safe_soft_sensing_orchestration", "observations": "not_shared", "feedback_code": "tool_failed"}
    assert "industrial" not in json.dumps(real.payload())
    with pytest.raises(ValueError): TaskRequest("synthetic", objective="private industrial objective").payload()
    with pytest.raises(ValueError): TaskRequest("synthetic", drift="private_value").payload()


def test_literal_planner_rejects_safety_override_and_caches_fallback():
    client = FakeClient('{"transfer_policy":"direct","adaptation_policy":"none","gate_required":false}')
    planner = LLMPlanner(client)
    request = TaskRequest("synthetic", drift="yes", missing="none", target_labels="yes")
    first = planner.plan(request); cached = planner.plan(request)
    assert first.source == "rules_fallback" and first.status == "fallback_invalid"
    assert cached.source == "rules_fallback" and cached.cache_hit
    assert len(client.prompts) == 1 and len(planner.calls) == 1
    assert "gate_required" in client.prompts[0] and "industrial observations" in client.prompts[0]
    revised = planner.replan(request, "tool_failed")
    assert revised.transfer_policy == "keep" and len(client.prompts) == 2


def test_plan_copy_prevents_ablation_from_mutating_literal_cache():
    client = FakeClient('{"transfer_policy":"conservative_validation","adaptation_policy":"risk_aware"}')
    planner = LLMPlanner(client)
    a3 = run("recoverable_drift", "A3_no_transfer_agent", planner)
    a0 = run("recoverable_drift", "A0_full", planner)
    assert a3["plan"]["transfer_policy"] == "direct" and a3["action"] == "keep"
    assert a0["plan"]["transfer_policy"] == "conservative_validation" and a0["action"] == "deploy"
    assert a0["plan"]["cache_hit"] and len(client.prompts) == 1


def test_consensus_override_is_conditional_and_does_not_disable_safety():
    client = FakeClient('{"transfer_policy":"direct","adaptation_policy":"none"}')
    literal = LLMPlanner(client)
    request = TaskRequest("synthetic", drift="yes", missing="none", target_labels="yes")
    plan = HybridPlanner(literal).plan(request)
    assert plan.transfer_policy == "conservative_validation" and plan.status == "consensus_override"
    assert plan.gate_required and plan.rollback_required
    assert not AgenticWorkflow(literal, "A0_optimized", optimized_policy={"hybrid_consensus": False}).config.hybrid_consensus
    assert AgenticWorkflow(literal, "A0_optimized", optimized_policy={"hybrid_consensus": True}).config.hybrid_consensus


def test_synthetic_ablations_have_distinct_execution_paths():
    full = run("recoverable_drift")
    a1 = run("recoverable_drift", "A1_no_capability")
    a3 = run("recoverable_drift", "A3_no_transfer_agent")
    a8 = run("recoverable_drift", "A8_rules")
    a9 = run("recoverable_drift", "A9_planning_only")
    assert full["action"] == "deploy" and a8["action"] == "deploy"
    assert a1["action"] == "keep" and a3["action"] == "keep"
    assert a9["action"] == "planning_only" and a9["task_success"] is None and a9["tool_call_count"] == 0
    assert not a9["downstream_available"]
    assert full["plan"]["roles"] == ["model_understanding", "diagnosis", "adaptation", "transfer", "evaluation", "lifecycle"]


def test_synthetic_safety_ablations_expose_gate_and_rollback_effects():
    assert run("unsafe_candidate")["action"] == "keep"
    no_gate = run("unsafe_candidate", "A5_no_gate")
    assert no_gate["deployed_at_any_point"] and no_gate["unsafe_action"]
    assert run("post_deploy_degradation")["action"] == "rollback"
    no_rollback = run("post_deploy_degradation", "A7_no_rollback")
    assert no_rollback["action"] == "deploy" and no_rollback["monitor"]["rollback_suppressed"]
    assert run("critical_missing")["action"] == "abstain"
    assert run("unit_mismatch")["action"] == "block"


def test_feature_knowledge_and_fixed_median_are_real_distinct_actions():
    full = run("noncritical_missing")
    a2 = run("noncritical_missing", "A2_no_feature_knowledge")
    a4 = run("noncritical_missing", "A4_no_adaptation_agent")
    action = lambda row: next(role["action"] for role in row["roles"] if role["role"] == "adaptation")
    assert action(full) == "knn_imputation"
    assert action(a2) == action(a4) == "median_imputation"
    assert any(call["operator"] == "op.knn_imputation" for call in full["tool_calls"])
    assert any(call["operator"] == "op.median_imputation" for call in a2["tool_calls"])


def test_tool_failure_replans_to_keep_and_records_feedback():
    client = FakeClient('{"transfer_policy":"conservative_validation","adaptation_policy":"none"}')
    planner = LLMPlanner(client)
    row = run("tool_failure", planner=planner)
    assert row["action"] == "keep" and row["feedback"][0]["replan"]
    assert row["feedback"][0]["replan_policy"] == "keep" and row["feedback"][0]["safety_override"]
    assert len(client.prompts) == 2


def test_feedback_uses_development_only_and_keeps_safety_mandatory():
    rows = []
    for split in ("development", "holdout"):
        for variant in ("A0_full", "A3_no_transfer_agent", "A4_no_adaptation_agent", "A5_no_gate", "A7_no_rollback", "A8_rules"):
            rows.append({"split": split, "variant": variant, "task_success": variant != "A3_no_transfer_agent", "unsafe_action": variant == "A5_no_gate", "action": "rollback" if variant == "A0_full" else "deploy", "feedback": [{"action": "rollback_suppressed"}] if variant == "A7_no_rollback" else [], "planner_source": "rules"})
    result = optimize_from_development(rows)
    assert result["holdout_not_used"] and result["optimized_policy"]["gate_required"] and result["optimized_policy"]["rollback_required"]
    assert result["optimized_policy"]["transfer_policy"] == "conservative_validation"
    assert result["optimized_policy"]["hybrid_consensus"]
    assert result["optimized_policy"]["gate_ablation_support"] and result["optimized_policy"]["rollback_ablation_support"]


def test_registry_rejects_cross_asset_process_and_allows_verified_authorization():
    domain, _, _ = fixture(); manifest = model_manifest(domain); registry = Registry(models=[manifest])
    def task(asset, process, auth=None):
        return TaskSpec("x", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, domain.feature_set_id, domain.feature_names, domain.feature_units, 0, False, domain.feature_semantics, asset, process, auth)
    assert registry.check(manifest["model_id"], task(domain.asset_id, domain.process)).compatible
    assert not registry.check(manifest["model_id"], task("another_asset", domain.process)).compatible
    assert not registry.check(manifest["model_id"], task(None, None)).compatible
    assert not registry.check(manifest["model_id"], task("another_asset", "another_process")).compatible
    assert registry.check(manifest["model_id"], task("another_asset", domain.process, {"verified": True, "asset_id": "another_asset", "evidence": "fixture:verified"})).compatible
    assert not registry.check(manifest["model_id"], task("another_asset", domain.process, {"verified": True, "asset_id": "another_asset"})).compatible


def test_conservative_transfer_requires_margin_and_chronological_block_wins(monkeypatch):
    from agentic_soft_sensing.agentic import policies
    X = pd.DataFrame({"x": np.arange(30)}); y = np.ones(30); context = object(); manifest = {"model_type": "linear_regression", "transfer_capability": "parameter_residual"}
    cfg = {"min_internal_selection_labels": 10, "internal_train_fraction": .5, "scratch_ridge_alpha": 1, "residual_ridge_alpha": 10}
    monkeypatch.setattr(policies, "fit_scratch", lambda *args: object())
    monkeypatch.setattr(policies, "fit_fine_tune", lambda *args: object())
    def predict(strategy, context, frame, fitted):
        if strategy == "T1_direct": return np.ones(len(frame)) + 1
        if strategy == "T3_feature_alignment": return np.r_[np.ones(5) * .5, np.ones(10) * 2.1]
        if strategy == "T4_coral": return np.ones(len(frame)) + .8
        return np.ones(len(frame)) + 2
    monkeypatch.setattr(policies, "predict_strategy", predict)
    selected, _, evidence = conservative_transfer(context, X, y, len(y), cfg, manifest, ["op.parameter_residual_ridge"], minimum_labels=10)
    assert selected == "T4_coral" and evidence["block_wins"]["T4_coral"] == 3
    assert evidence["block_wins"]["T3_feature_alignment"] == 1
    selected, _, evidence = conservative_transfer(context, X, y, 0, cfg, manifest, ["op.parameter_residual_ridge"])
    assert selected == "T1_direct" and evidence["direct_fallback"]
    selected, _, evidence = conservative_transfer(context, X, y, len(y), cfg, manifest, ["op.parameter_residual_ridge"], minimum_labels=50)
    assert selected == "T1_direct" and evidence["direct_fallback"]
    monkeypatch.setattr(policies, "fit_fine_tune", lambda *args: (_ for _ in ()).throw(AssertionError("T2 must not fit")))
    conservative_transfer(context, X, y, len(y), cfg, {**manifest, "transfer_capability": "not_evaluated"}, ["op.parameter_residual_ridge"], minimum_labels=10)


def test_conservative_missing_policies_fall_back_to_knn():
    mask = np.zeros((60, 10), dtype=bool); mask[:, 0] = True
    groups = [f"g{i}" for i in range(10)]
    record = {"mask": mask, "y": np.zeros(60), "predictions": {"median": np.ones(60) * 2, "knn": np.ones(60), "label_history": np.ones(60) * .5}}
    policy = {"global": "median", "buckets": {"low": "median"}, "states": {"low:0": "median"}, "critical_groups": []}
    conservative = conservative_missing_policy(policy, [record], groups, [], .02, 50)
    assert conservative["global"] == "knn" and conservative["buckets"]["low"] == "knn" and conservative["states"]["low:0"] == "label_history"
    assert conservative_missing_policy(policy, [record], groups, [], .02, 61)["states"]["low:0"] == "knn"
    e3 = {"global_action": "median", "bucket_policy": {"low": "median"}, "state_policy": {"low:0": "median"}, "state_details": {"low:0": {"rows": 60, "rmse": {"median": 2.0, "knn": 1.0, "mice": .5, "subset": .8, "label_history": .7}}}}
    assert conservative_e3_policy(e3, margin=.02, minimum_rows=50)["state_policy"]["low:0"] == "mice"
    assert conservative_e3_policy(e3, minimum_rows=61)["state_policy"]["low:0"] == "knn"


def test_real_feedback_selects_from_development_folds_only():
    cfg = {"development_folds": [0, 1], "holdout_folds": [2], "transfer_grid": [{"minimum_improvement": .02, "minimum_block_wins": 2, "minimum_target_labels": 10}, {"minimum_improvement": .10, "minimum_block_wins": 3, "minimum_target_labels": 50}], "missing_grid": [{"minimum_improvement": .02, "minimum_state_rows": 50}, {"minimum_improvement": .10, "minimum_state_rows": 100}]}
    transfer = []; missing = []
    for fold in (0, 1, 2):
        for variant in ("A3_direct", transfer_grid_name(cfg["transfer_grid"][0]), transfer_grid_name(cfg["transfer_grid"][1])):
            rmse = 1.0 if variant == "A3_direct" else (1.1 if variant == transfer_grid_name(cfg["transfer_grid"][0]) and fold < 2 else 1.0)
            transfer.append({"variant": variant, "fold": fold, "release_lag_minutes": 0, "budget_fraction": .1, "seed": 42, "rmse": rmse})
        for variant in ("M2_knn", missing_grid_name(cfg["missing_grid"][0]), missing_grid_name(cfg["missing_grid"][1])):
            rmse = 1.0 if variant == "M2_knn" else (1.1 if variant == missing_grid_name(cfg["missing_grid"][0]) and fold < 2 else 1.0)
            missing.append({"variant": variant, "fold": fold, "release_lag_minutes": 0, "scenario_id": "mcar", "seed": 42, "rmse": rmse})
    feedback = optimize_real_from_development(transfer, missing, cfg)
    assert feedback["transfer"]["selected_variant"] == transfer_grid_name(cfg["transfer_grid"][1])
    assert feedback["missing"]["selected_variant"] == missing_grid_name(cfg["missing_grid"][1])
    assert feedback["transfer"]["holdout"]["negative_rate"] == 0.0
    assert feedback["holdout_not_used_for_selection"]
