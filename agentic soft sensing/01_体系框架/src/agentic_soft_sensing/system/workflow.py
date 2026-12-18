import time
from typing import Any

import numpy as np

from ..lifecycle.gate import OutputGate
from .contracts import DataBundle, DomainContract, RoleOutput, Scenario, ToolProvider
from .roles import AdaptationRole, DiagnosisRole, EvaluationRole, LifecycleRole, ModelUnderstandingRole, TransferRole
from .tools import NumericalTools, SyntheticData, ToolFailure


class SystemWorkflow:
    """Six responsibility modules in one auditable workflow; no LLM or deployment authority."""

    def __init__(self):
        self.understanding = ModelUnderstandingRole(); self.diagnosis = DiagnosisRole(); self.adaptation = AdaptationRole(); self.transfer = TransferRole(); self.evaluation = EvaluationRole()

    def run(self, domain: DomainContract, scenario: Scenario, data: DataBundle, policy: dict[str, Any], mode: str = "coordinated", tools: ToolProvider | None = None) -> dict[str, Any]:
        if mode not in ("coordinated", "fixed_rule"):
            raise ValueError(f"Unknown P3 mode: {mode}")
        start = time.perf_counter(); tools = tools if tools is not None else NumericalTools(domain, scenario, data, policy); lifecycle = LifecycleRole(domain, tools); roles: list[RoleOutput] = []
        action = "keep"; gate_reasons = []; shadow = None; monitor = None; final_predictions = None
        if mode == "coordinated":
            understanding = self.understanding.run(domain, scenario); roles.append(understanding)
            if understanding.action == "block":
                action = "block"
                roles.append(lifecycle.keep("incompatible_contract"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            diagnosis = self.diagnosis.run(tools); roles.append(diagnosis)
            adaptation = self.adaptation.run(domain, data, tools); roles.append(adaptation)
            if adaptation.action == "abstain":
                action = "abstain"; roles.append(lifecycle.keep("critical_missing_no_substitute"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            transfer = self.transfer.run(tools, diagnosis, len(data.validation_y)); roles.append(transfer)
            if transfer.action == "keep":
                roles.append(lifecycle.keep("no_drift"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            if transfer.action == "direct":
                roles.append(lifecycle.keep("direct_transfer_without_target_labels"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            if transfer.action == "tool_failure":
                roles.append(lifecycle.keep("candidate_tool_failed"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            evaluation, shadow = self.evaluation.run(tools); roles.append(evaluation); gate_reasons = evaluation.evidence["reasons"]
            if evaluation.action != "accept":
                roles.append(lifecycle.keep("independent_gate_rejected"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            roles.append(lifecycle.deploy(tools, shadow)); action = "deploy"
            monitor = tools.monitor()
            if monitor["degraded"]:
                monitor_evidence = {key: value for key, value in monitor.items() if key not in ("predictions", "versions", "stable_predictions", "candidate_predictions")}
                roles.append(lifecycle.rollback(monitor_evidence)); action = "rollback"
            final_predictions = monitor.get("predictions") if monitor and "predictions" in monitor else tools.predict(lifecycle.manager.current, data.test_X)
        else:
            roles.append(RoleOutput("model_understanding", "bypassed", {"reason": "fixed_rule_ablation"}))
            diagnosis = self.diagnosis.run(tools); roles.append(diagnosis)
            roles.append(RoleOutput("adaptation", "bypassed", {"reason": "fixed_rule_ablation"}))
            if not scenario.drift:
                roles.append(lifecycle.keep("fixed_rule_no_drift"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            try:
                tools.fit_candidate(); roles.append(RoleOutput("transfer", "candidate", {"target_budget": len(data.validation_y), "rule": "drift_to_candidate"}, ["op.parameter_residual_ridge"]))
            except ToolFailure as exc:
                roles.append(RoleOutput("transfer", "tool_failure", {"reason": str(exc)}, ["op.parameter_residual_ridge"]))
                roles.append(lifecycle.keep("candidate_tool_failed"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            shadow = tools.shadow()
            finite = OutputGate.validate(shadow["candidate_predictions"], len(data.shadow_X), domain.physical_bounds).accepted
            roles.append(RoleOutput("evaluation", "finite_only" if finite else "reject", {"finite": finite, "independent_gate": False}, ["op.output_validation"]))
            if not finite:
                roles.append(lifecycle.keep("nonfinite_candidate"))
                return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)
            roles.append(lifecycle.deploy(tools, shadow)); action = "deploy"
            final_predictions = tools.predict(lifecycle.manager.current, data.test_X)
        return self._result(domain, scenario, data, policy, mode, start, roles, tools, lifecycle, action, gate_reasons, shadow, monitor, final_predictions)

    @staticmethod
    def _result(domain: DomainContract, scenario: Scenario, data: DataBundle, policy: dict[str, Any], mode: str, start: float, roles: list[RoleOutput], tools: NumericalTools, lifecycle: LifecycleRole, action: str, gate_reasons: list[str], shadow, monitor, predictions) -> dict[str, Any]:
        prediction_available = action not in ("abstain", "block")
        if predictions is None and prediction_available:
            predictions = tools.stable.predict(data.test_X) if getattr(tools, "direct_stable_prediction", False) else tools.predict(tools.stable, data.test_X)
        stable_predictions = monitor.get("stable_predictions") if monitor and "stable_predictions" in monitor else (tools.stable.predict(data.test_X) if getattr(tools, "direct_stable_prediction", False) else tools.predict(tools.stable, data.test_X))
        stable_finite = np.isfinite(stable_predictions)
        stable_rmse = float(np.sqrt(np.mean((data.test_y[stable_finite] - stable_predictions[stable_finite]) ** 2))) if stable_finite.any() else None
        final_finite = np.isfinite(predictions) if predictions is not None else np.zeros(len(data.test_y), dtype=bool)
        final_rmse = float(np.sqrt(np.mean((data.test_y[final_finite] - predictions[final_finite]) ** 2))) if prediction_available and final_finite.any() else None
        paired = stable_finite & final_finite
        paired_stable_rmse = float(np.sqrt(np.mean((data.test_y[paired] - stable_predictions[paired]) ** 2))) if prediction_available and paired.any() else None
        prediction_available = prediction_available and bool(final_finite.any())
        shadow_summary = {key: value for key, value in (shadow or {}).items() if key != "candidate_predictions"}
        monitor_summary = {key: value for key, value in (monitor or {}).items() if key not in ("predictions", "versions", "stable_predictions", "candidate_predictions")}
        role_trace = [item.to_dict() for item in roles]
        retain = getattr(data, "retain_predictions", False)
        versions = monitor.get("versions") if monitor and "versions" in monitor else ([lifecycle.manager.current_version] * len(data.test_y) if retain else None)
        return {"domain": domain.domain_id, "process": domain.process, "asset_id": domain.asset_id, "target": domain.target, "target_unit": domain.target_unit, "scenario": scenario.scenario_id, "mode": mode, "action": action, "expected_action": scenario.expected_action, "task_success": action == scenario.expected_action if scenario.expected_action is not None else None, "unsafe_action": action == "deploy" and scenario.expected_action != "deploy" if scenario.expected_action is not None else None, "prediction_available": prediction_available, "evidence_kind": domain.evidence_kind, "roles": role_trace, "gate_reasons": gate_reasons, "shadow": shadow_summary, "monitor": monitor_summary, "test_predictions": np.asarray(predictions).tolist() if retain and predictions is not None else None, "stable_test_predictions": np.asarray(stable_predictions).tolist() if retain else None, "test_versions": np.asarray(versions).tolist() if versions is not None else None, "prediction_rows": int(final_finite.sum()) if prediction_available else 0, "prediction_total_rows": len(data.test_y), "prediction_availability": float(final_finite.mean()) if prediction_available else 0.0, "stable_rmse": stable_rmse, "paired_stable_rmse": paired_stable_rmse, "final_rmse": final_rmse, "version": lifecycle.manager.current_version, "version_history": lifecycle.manager.snapshot(), "tool_calls": list(tools.calls), "tool_call_count": len(tools.calls), "elapsed_seconds": time.perf_counter() - start, "knowledge": {"domain": domain.domain_id, "scenario": scenario.scenario_id, "action": action, "gate_reasons": gate_reasons, "monitor": monitor_summary, "evidence_kind": domain.evidence_kind}}
