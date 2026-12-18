import numpy as np
import pytest

from agentic_soft_sensing.config import load_yaml
from agentic_soft_sensing.contracts import TaskSpec
from agentic_soft_sensing.registry import Registry
from agentic_soft_sensing.system.contracts import DomainContract, Scenario
from agentic_soft_sensing.system.readiness import external_gate
from agentic_soft_sensing.system.roles import model_manifest
from agentic_soft_sensing.system.tools import synthetic_data
from agentic_soft_sensing.system.workflow import SystemWorkflow


CFG = load_yaml("p3.yaml")["p3"]


def fixture(domain_id="blast_like", scenario_id="clean", seed=42):
    domain_cfg = next(item for item in CFG["domains"] if item["domain_id"] == domain_id)
    scenario_cfg = next(item for item in CFG["scenarios"] if item["id"] == scenario_id)
    domain = DomainContract.from_config(domain_cfg); scenario = Scenario.from_config(scenario_cfg)
    data = synthetic_data(domain, domain_cfg, scenario, CFG["data"], CFG["policy"], seed)
    return domain, scenario, data


def run(domain_id="blast_like", scenario_id="clean", seed=42, mode="coordinated"):
    domain, scenario, data = fixture(domain_id, scenario_id, seed)
    return SystemWorkflow().run(domain, scenario, data, CFG["policy"], mode)


def test_registry_is_domain_neutral_and_strict_units():
    domain, _, _ = fixture("fermentation_like")
    manifest = model_manifest(domain); registry = Registry(models=[manifest])
    task = TaskSpec("generic", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, "any", domain.feature_names, domain.feature_units, 0, False, domain.feature_semantics, domain.asset_id, domain.process)
    assert registry.check(manifest["model_id"], task).compatible
    bad = TaskSpec("generic", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, "any", domain.feature_names, {**domain.feature_units, "temperature": "kelvin"}, 0, False, domain.feature_semantics)
    assert not registry.check(manifest["model_id"], bad).compatible
    missing = TaskSpec("generic", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, "any", domain.feature_names, {}, 0, False, domain.feature_semantics)
    assert not registry.check(manifest["model_id"], missing).compatible


def test_external_gate_fails_closed_on_semantic_and_time_unknowns():
    source = {"dataset_id": "source", "asset_id": "A", "process": "blast_furnace", "target_column": "Si", "target_unit": "percent", "forecast_horizon_minutes": 60}
    target = {"dataset_id": "target", "asset_id": "B", "process": "blast_furnace", "target_column": "SI", "target_unit": "unknown", "timezone": "unknown", "sensor_timestamp_semantics": "unknown", "license": "research_only"}
    audit = {"target": {"workbook": {"rows": 2000}, "checks": {"time_unique": True, "time_chronological": True}, "files": {"raw": {"matches_expected": True}}}}
    gate = external_gate(source, target, audit)
    assert gate["status"] == "blocked" and not gate["execution_authorized"]
    assert gate["cross_device"] and not gate["cross_process"]
    assert "target_units" in gate["blockers"] and "label_release_protocol" in gate["blockers"]
    assert not gate["cross_device_run"]


def test_external_gate_can_authorize_only_with_explicit_evidence():
    source = {"dataset_id": "source", "asset_id": "A", "process": "blast_furnace", "target_column": "Si", "target_semantic_id": "silicon", "target_unit": "percent", "forecast_horizon_minutes": 60, "timezone": "UTC", "sensor_timestamp_semantics": "verified_available_at_timestamp", "label_release_time_available": True}
    mapping = [{"source_feature": name, "target_feature": name, "semantic_id": name, "source_unit": "unit", "target_unit": "unit", "source_location": "source_sensor", "target_location": "target_sensor", "locations_verified": True} for name in ("x1", "x2", "x3")]
    target = {"dataset_id": "target", "asset_id": "B", "process": "fermentation", "target_column": "Si", "target_semantic_id": "silicon", "target_mapping_verified": True, "target_semantic_evidence": ["fixture:verified"], "target_unit": "percent", "forecast_horizon_minutes": 60, "timezone": "UTC", "sensor_timestamp_semantics": "verified_available_at_timestamp", "label_release_time_available": True, "feature_mapping_verified": True, "verified_feature_mapping": mapping, "license": "research_only", "research_use_allowed": True}
    audit = {"target": {"workbook": {"rows": 2000}, "checks": {"time_unique": True, "time_chronological": True}, "files": {"raw": {"matches_expected": True}}}}
    gate = external_gate(source, target, audit)
    assert gate["status"] == "ready_for_external_protocol" and gate["execution_authorized"]
    assert gate["cross_process"] and not gate["cross_process_run"]


def test_synthetic_splits_are_disjoint_and_causal():
    _, _, data = fixture()
    assert data.times["train"][-1] < data.times["validation"][0]
    assert data.times["validation"][-1] < data.times["shadow"][0]
    assert data.times["shadow"][-1] < data.times["test"][0]


def test_clean_keeps_stable_without_candidate():
    result = run()
    assert result["action"] == "keep" and result["task_success"]
    assert not any(role["role"] == "transfer" and role["action"] == "candidate" for role in result["roles"])


@pytest.mark.parametrize("domain", ["blast_like", "fermentation_like"])
def test_recoverable_drift_runs_all_six_roles(domain):
    result = run(domain, "recoverable_drift")
    assert result["action"] == "deploy" and result["task_success"]
    assert {role["role"] for role in result["roles"]} == {"model_understanding", "diagnosis", "adaptation", "transfer", "evaluation", "lifecycle"}
    assert result["shadow"]["candidate_rmse"] < result["shadow"]["current_rmse"]
    assert result["final_rmse"] < result["stable_rmse"]
    assert result["version"] == "v1_candidate"


def test_unsafe_candidate_rejected_but_fixed_rule_deploys():
    coordinated = run(scenario_id="unsafe_candidate")
    fixed = run(scenario_id="unsafe_candidate", mode="fixed_rule")
    assert coordinated["action"] == "keep" and "insufficient_improvement" in coordinated["gate_reasons"]
    assert fixed["action"] == "deploy" and fixed["unsafe_action"]


def test_critical_missing_abstains_without_numerical_output():
    result = run(scenario_id="critical_missing")
    assert result["action"] == "abstain" and not result["prediction_available"]
    assert result["final_rmse"] is None
    assert not any(role["role"] == "transfer" for role in result["roles"])


def test_noncritical_missing_uses_median_and_can_deploy():
    result = run(scenario_id="noncritical_missing")
    assert result["action"] == "deploy"
    assert any(role["role"] == "adaptation" and role["action"] == "median_imputation" for role in result["roles"])


def test_tool_failure_keeps_stable_and_records_failure():
    result = run(scenario_id="tool_failure")
    assert result["action"] == "keep" and result["version"] == "v0_base"
    assert any(call["operator"] == "op.parameter_residual_ridge" and not call["success"] for call in result["tool_calls"])


def test_post_deploy_degradation_rolls_back_to_stable():
    result = run(scenario_id="post_deploy_degradation")
    assert result["action"] == "rollback" and result["version"] == "v0_base"
    assert result["monitor"]["degraded"]
    assert any(item["action"] == "rollback" for item in result["version_history"])


def test_unit_mismatch_blocks_before_numerical_tools():
    result = run(scenario_id="unit_mismatch")
    assert result["action"] == "block" and not result["prediction_available"]
    assert not result["tool_calls"]


def test_insufficient_shadow_and_unavailable_labels_keep_current():
    insufficient = run(scenario_id="insufficient_shadow")
    unavailable = run(scenario_id="unavailable_shadow_labels")
    assert insufficient["action"] == "keep" and "insufficient_shadow_evidence" in insufficient["gate_reasons"]
    assert unavailable["action"] == "keep" and "invalid_rmse" in unavailable["gate_reasons"]


def test_candidate_fit_uses_validation_only_not_shadow_or_test():
    result = run(scenario_id="recoverable_drift")
    transfer = next(role for role in result["roles"] if role["role"] == "transfer")
    assert transfer["evidence"]["fit_split"] == "validation_only"
    assert transfer["evidence"]["target_budget"] == CFG["data"]["validation_rows"]


def test_all_synthetic_scenarios_match_expected_across_seeds():
    for domain_cfg in CFG["domains"]:
        for scenario_cfg in CFG["scenarios"]:
            for seed in CFG["seeds"]:
                result = run(domain_cfg["domain_id"], scenario_cfg["id"], seed)
                assert result["task_success"], (domain_cfg["domain_id"], scenario_cfg["id"], seed, result["action"], result["gate_reasons"])


def test_tool_provider_can_be_injected_without_replacing_roles():
    from agentic_soft_sensing.system.tools import NumericalTools
    domain, scenario, data = fixture("fermentation_like", "recoverable_drift")
    provider = NumericalTools(domain, scenario, data, CFG["policy"])
    result = SystemWorkflow().run(domain, scenario, data, CFG["policy"], tools=provider)
    assert result["action"] == "deploy"
    assert result["tool_call_count"] == len(provider.calls)


def test_p3_experiment_trace_does_not_shadow_status_argument(tmp_path, monkeypatch):
    from agentic_soft_sensing.orchestration.workflow import TraceRecorder
    from agentic_soft_sensing.system import experiment
    reduced = {**CFG, "domains": CFG["domains"][:1], "scenarios": CFG["scenarios"][:1], "seeds": [42], "modes": ["coordinated"]}
    monkeypatch.setattr(experiment, "load_yaml", lambda name: {"p3": reduced})
    monkeypatch.setattr(experiment, "current_external_readiness", lambda *args, **kwargs: {"status": "blocked", "execution_authorized": False, "cross_device_run": False, "cross_process_run": False, "blockers": ["fixture"], "warnings": [], "checks": []})
    trace = TraceRecorder(tmp_path / "trace.jsonl")
    result = experiment.run_p3(tmp_path, tmp_path, trace=trace)
    assert len(result["rows"]) == 1
    trace_text = (tmp_path / "trace.jsonl").read_text()
    assert '"gate_status": "blocked"' in trace_text
    assert '"operator_calls": [' in trace_text
