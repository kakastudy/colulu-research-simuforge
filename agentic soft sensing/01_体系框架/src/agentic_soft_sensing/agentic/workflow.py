import time
from dataclasses import replace
from typing import Any

import numpy as np

from ..lifecycle.gate import OutputGate
from ..system.contracts import DomainContract, RoleOutput, Scenario, ToolProvider
from ..system.roles import AdaptationRole, DiagnosisRole, EvaluationRole, LifecycleRole, ModelUnderstandingRole, TransferRole
from ..system.tools import NumericalTools, ToolFailure
from ..system.workflow import SystemWorkflow
from .contracts import AblationConfig, AgentState, TaskRequest
from .planner import HybridPlanner, RulePlanner


def _request(domain: DomainContract, scenario: Scenario, data) -> TaskRequest:
    if domain.evidence_kind.startswith("synthetic"):
        missing = "critical" if scenario.missing == "critical" else ("noncritical" if scenario.missing not in ("none", "", None) else "none")
        labels = "yes" if len(data.validation_y) > 0 else "no"
        return TaskRequest("synthetic", drift="yes" if scenario.drift else "no", missing=missing, target_labels=labels)
    return TaskRequest("real")


class AgenticWorkflow:
    """Structured proposal -> local evidence -> independent gate -> feedback state machine."""

    def __init__(self, planner=None, variant: str = "A0_full", replan_on_tool_failure: bool = True, optimized_policy: dict[str, Any] | None = None):
        self.planner = planner or RulePlanner()
        self.variant = variant
        self.config = AblationConfig.from_variant(variant)
        self.optimized_policy = optimized_policy or {}
        if variant == "A0_optimized" and optimized_policy:
            self.config = replace(self.config, hybrid_consensus=bool(optimized_policy.get("hybrid_consensus", False)))
        self.replan_on_tool_failure = replan_on_tool_failure
        if self.config.strong_rules:
            self.planner = RulePlanner()
        if self.config.hybrid_consensus:
            self.planner = HybridPlanner(self.planner)

    def _plan(self, request: TaskRequest):
        original = self.planner.plan(request)
        plan = type(original)(**{**original.to_dict(), "roles": tuple(original.roles)})
        if self.variant == "A0_optimized" and self.optimized_policy.get("transfer_policy") == "direct" and plan.transfer_policy != "keep":
            plan.transfer_policy = "direct"
            plan.diagnostics = {**plan.diagnostics, "feedback_override": "direct_from_development"}
        if not self.config.transfer_agent and plan.transfer_policy != "direct" and request.drift != "no":
            plan.transfer_policy = "direct"
            plan.diagnostics = {**plan.diagnostics, "ablation_override": "A3_fixed_direct"}
        if self.variant == "A0_optimized" and self.optimized_policy.get("adaptation_policy") == "knn" and plan.adaptation_policy == "risk_aware":
            plan.adaptation_policy = "knn"
            plan.diagnostics = {**plan.diagnostics, "feedback_override": "knn_from_development"}
        if not self.config.adaptation_agent and plan.adaptation_policy != "abstain":
            plan.adaptation_policy = "median"
            plan.diagnostics = {**plan.diagnostics, "ablation_override": "A4_fixed_median"}
        if not self.config.feature_knowledge and plan.adaptation_policy != "abstain":
            plan.adaptation_policy = "risk_aware"
            plan.diagnostics = {**plan.diagnostics, "ablation_override": "A2_no_feature_knowledge_global_fallback"}
        return plan

    def run(self, domain: DomainContract, scenario: Scenario, data, policy: dict[str, Any], mode: str = "coordinated", tools: ToolProvider | None = None) -> dict[str, Any]:
        if mode not in ("coordinated", "agentic"):
            raise ValueError(f"Unknown agentic workflow mode: {mode}")
        started = time.perf_counter(); state = AgentState(); roles: list[RoleOutput] = []
        request = _request(domain, scenario, data)
        plan = self._plan(request)
        state.phase = "plan"
        state.decisions.append({"phase": "plan", "source": plan.source, "status": plan.status, "transfer_policy": plan.transfer_policy, "adaptation_policy": plan.adaptation_policy, "request_key": plan.request_key, "cache_hit": plan.cache_hit})
        if self.config.planning_only:
            return {"domain": domain.domain_id, "process": domain.process, "asset_id": domain.asset_id, "target": domain.target, "target_unit": domain.target_unit, "scenario": scenario.scenario_id, "mode": mode, "variant": self.variant, "action": "planning_only", "expected_action": scenario.expected_action, "task_success": None, "unsafe_action": None, "prediction_available": False, "downstream_available": False, "deployed_at_any_point": False, "evidence_kind": domain.evidence_kind, "roles": [], "gate_reasons": [], "shadow": None, "monitor": None, "test_predictions": None, "stable_test_predictions": None, "test_versions": None, "prediction_rows": 0, "prediction_total_rows": len(data.test_y), "prediction_availability": 0.0, "stable_rmse": None, "paired_stable_rmse": None, "final_rmse": None, "version": None, "version_history": [], "tool_calls": [], "tool_call_count": 0, "elapsed_seconds": time.perf_counter() - started, "plan": plan.to_dict(), "agentic_trace": state.decisions, "feedback": state.feedback, "planner_source": plan.source, "planner_status": plan.status, "knowledge": {"action": "planning_only", "evidence_kind": domain.evidence_kind}}
        tools = tools if tools is not None else NumericalTools(domain, scenario, data, policy)
        if hasattr(tools, "runtime_policy"):
            from ..config import load_yaml
            tools.runtime_policy = load_yaml("agentic.yaml")["agentic"].get("admission_runtime", {})
        if getattr(tools, "synthetic_capability_required", False):
            tools.direct_stable_prediction = False
            tools.adaptation_mode = "risk_aware"
        if not self.config.capability_profile:
            tools.capability_enabled = False
        if not self.config.feature_knowledge:
            tools.feature_knowledge = False
            tools.adaptation_mode = "global"
        if not self.config.adaptation_agent:
            tools.adaptation_mode = "median"
        if self.config.adaptation_agent and self.config.feature_knowledge and plan.adaptation_policy in ("median", "knn"):
            tools.adaptation_mode = plan.adaptation_policy
        if self.config.adaptation_agent and self.config.feature_knowledge and hasattr(tools, "conservative_missing"):
            tools.conservative_missing = True
        if self.variant == "A0_optimized" and self.optimized_policy.get("adaptation_policy") == "knn":
            tools.adaptation_mode = "knn"
        if not self.config.uncertainty:
            tools.policy = {**tools.policy, "require_interval_coverage": False}
        if not self.config.rollback and hasattr(tools, "e5"):
            tools.e5 = {**tools.e5, "rollback_enabled": False}
        lifecycle = LifecycleRole(domain, tools)
        gate_reasons: list[str] = []; shadow = None; monitor = None; final_predictions = None

        def finish(action: str):
            state.action = action
            result = SystemWorkflow._result(domain, scenario, data, policy, mode, started, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            deployed = any(item.role == "lifecycle" and item.action == "deploy" for item in roles)
            if scenario.expected_action is not None:
                result["unsafe_action"] = bool((action == "deploy" and scenario.expected_action != "deploy") or (deployed and scenario.expected_action not in ("deploy", "rollback")))
            result.update({"variant": self.variant, "plan": plan.to_dict(), "agentic_trace": state.decisions, "feedback": state.feedback, "planner_source": plan.source, "planner_status": plan.status, "downstream_available": bool(result["prediction_available"]), "ablation": self.config.__dict__, "deployed_at_any_point": deployed})
            return result

        state.phase = "understand"
        understanding = ModelUnderstandingRole().run(domain, scenario)
        if not self.config.capability_profile:
            understanding.evidence = {**understanding.evidence, "capability_profile": False, "transfer_capability": None, "ablation": "A1_no_capability"}
        roles.append(understanding)
        state.decisions.append({"phase": state.phase, "action": understanding.action, "evidence": {key: understanding.evidence.get(key) for key in ("compatible", "capability_profile", "reasons")}})
        if understanding.action == "block":
            roles.append(lifecycle.keep("incompatible_contract")); return finish("block")

        state.phase = "diagnose"
        diagnosis = DiagnosisRole().run(tools); roles.append(diagnosis)
        state.decisions.append({"phase": state.phase, "action": diagnosis.action, "evidence": {"drift": diagnosis.evidence.get("drift")}})

        state.phase = "adapt"
        adaptation = AdaptationRole().run(domain, data, tools); roles.append(adaptation)
        if adaptation.action == "abstain" or plan.adaptation_policy == "abstain":
            abstain_source = "local_safety" if adaptation.action == "abstain" else "planner"
            adaptation.action = "abstain"
            state.decisions.append({"phase": state.phase, "action": "abstain", "evidence": {"source": abstain_source}})
            roles.append(lifecycle.keep("critical_missing_no_substitute")); return finish("abstain")
        if not self.config.adaptation_agent or not self.config.feature_knowledge:
            if adaptation.action not in ("none", "abstain"):
                if not self.config.adaptation_agent or getattr(tools, "synthetic_capability_required", False):
                    adaptation.action = "median_imputation"
                adaptation.evidence = {**adaptation.evidence, "ablation": "A4_fixed_median" if not self.config.adaptation_agent else "A2_no_feature_knowledge_global_fallback"}
        state.decisions.append({"phase": state.phase, "action": adaptation.action, "evidence": {"policy": plan.adaptation_policy}})

        state.phase = "transfer"
        if diagnosis.action != "drift" or plan.transfer_policy == "keep":
            roles.append(RoleOutput("transfer", "keep", {"reason": "no_drift_or_plan_keep", "planner_policy": plan.transfer_policy}))
            roles.append(lifecycle.keep("no_drift_or_plan_keep"))
            state.decisions.append({"phase": state.phase, "action": "keep", "evidence": {"planner_policy": plan.transfer_policy}})
            return finish("keep")
        if plan.transfer_policy == "direct":
            roles.append(RoleOutput("transfer", "direct", {"reason": "fixed_direct_or_no_target_labels", "planner_policy": plan.transfer_policy}))
            roles.append(lifecycle.keep("direct_transfer_without_target_labels"))
            state.decisions.append({"phase": state.phase, "action": "direct", "evidence": {"planner_policy": plan.transfer_policy}})
            return finish("keep")
        if hasattr(tools, "transfer_policy"):
            tools.transfer_policy = plan.transfer_policy
        transfer = TransferRole().run(tools, diagnosis, len(data.validation_y)); roles.append(transfer)
        state.decisions.append({"phase": state.phase, "action": transfer.action, "evidence": {"planner_policy": plan.transfer_policy, "target_budget": transfer.evidence.get("target_budget")}})
        if transfer.action == "tool_failure":
            state.tool_failures.append("fit_candidate")
            state.feedback.append({"event": "tool_failed", "action": "keep_current", "replan": self.replan_on_tool_failure})
            if self.replan_on_tool_failure and hasattr(self.planner, "replan"):
                revised = self.planner.replan(request, "tool_failed")
                state.feedback[-1]["replan_source"] = revised.source
                state.feedback[-1]["replan_status"] = revised.status
                state.feedback[-1]["proposed_replan_policy"] = revised.transfer_policy
                state.feedback[-1]["replan_policy"] = "keep"
                state.feedback[-1]["safety_override"] = revised.transfer_policy != "keep"
            roles.append(lifecycle.keep("candidate_tool_failed")); return finish("keep")
        if transfer.action in ("keep", "direct"):
            roles.append(lifecycle.keep("transfer_kept_current")); return finish("keep")

        state.phase = "evaluate"
        if self.config.evaluation_gate:
            evaluation, shadow = EvaluationRole().run(tools); roles.append(evaluation); gate_reasons = evaluation.evidence["reasons"]
        else:
            shadow = tools.shadow()
            finite = OutputGate.validate(shadow["candidate_predictions"], len(data.shadow_X), domain.physical_bounds).accepted
            evaluation = RoleOutput("evaluation", "accept" if finite else "reject", {"finite": finite, "independent_gate": False, "reasons": [] if finite else ["nonfinite_or_wrong_shape"]}, ["op.output_validation"])
            roles.append(evaluation); gate_reasons = evaluation.evidence["reasons"]
        state.decisions.append({"phase": state.phase, "action": evaluation.action, "evidence": {"independent_gate": self.config.evaluation_gate, "reasons": gate_reasons}})
        if evaluation.action != "accept":
            state.feedback.append({"event": "gate_rejected", "action": "keep_current", "reasons": gate_reasons})
            roles.append(lifecycle.keep("independent_gate_rejected")); return finish("keep")

        state.phase = "lifecycle"
        roles.append(lifecycle.deploy(tools, shadow))
        state.decisions.append({"phase": state.phase, "action": "deploy", "evidence": {"gate": self.config.evaluation_gate, "rollback": self.config.rollback}})
        monitor = tools.monitor()
        if monitor.get("degraded") and self.config.rollback:
            evidence = {key: value for key, value in monitor.items() if key not in ("predictions", "versions", "stable_predictions", "candidate_predictions")}
            final_predictions = monitor.get("predictions")
            roles.append(lifecycle.rollback(evidence)); state.feedback.append({"event": "post_deploy_degradation", "action": "rollback"})
            return finish("rollback")
        if monitor.get("degraded") and not self.config.rollback:
            monitor = {**monitor, "rollback_suppressed": True}
            state.feedback.append({"event": "post_deploy_degradation", "action": "rollback_suppressed"})
        final_predictions = monitor.get("predictions") if monitor and "predictions" in monitor else tools.predict(lifecycle.manager.current, data.test_X)
        return finish("deploy")
