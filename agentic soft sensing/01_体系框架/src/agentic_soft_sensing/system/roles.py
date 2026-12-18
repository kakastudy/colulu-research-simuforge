from typing import Any

import numpy as np

from ..contracts import TaskSpec
from ..lifecycle.manager import LifecycleManager
from ..registry import Registry
from .contracts import DomainContract, RoleOutput, Scenario
from .tools import NumericalTools, ToolFailure


def model_manifest(domain: DomainContract) -> dict[str, Any]:
    if domain.model_id:
        manifest = dict(Registry().model(domain.model_id))
        manifest["feature_set"] = domain.feature_set_id
        manifest["required_features"] = list(domain.feature_names)
        manifest["feature_units"] = {**manifest.get("feature_units", {}), **domain.feature_units}
        manifest["feature_semantics"] = dict(domain.feature_semantics)
        manifest["require_feature_units"] = True
        manifest["unknown_feature_units"] = [name for name in domain.feature_names if name in manifest["feature_units"] and manifest["feature_units"][name] is None]
        manifest["feature_unit_policy"] = "require_all_known_required_units; explicitly_unknown_units_are_not_validated"
        manifest["require_feature_semantics"] = True
        manifest["transfer_capability"] = "parameter_residual"
        manifest["missing_tolerance"] = "e3_grouped_planner_train_only_validation_calibrated"
        manifest["input_schema"] = {"feature_set": domain.feature_set_id, "required_features": list(domain.feature_names), "feature_units": dict(domain.feature_units), "feature_semantics": dict(domain.feature_semantics)}
        manifest["training_domain"] = {"asset_id": domain.asset_id, "process": domain.process, "evidence_kind": domain.evidence_kind}
        manifest["applicability_domain"] = {"asset_id": domain.asset_id, "process": domain.process, "evidence_kind": domain.evidence_kind}
        return manifest
    return {"model_id": f"{domain.domain_id}_ridge", "version": "1.0.0", "model_type": "linear_regression", "feature_set": domain.feature_set_id, "required_features": list(domain.feature_names), "feature_units": dict(domain.feature_units), "feature_semantics": dict(domain.feature_semantics), "require_feature_units": True, "require_feature_semantics": True, "unknown_feature_units": [name for name in domain.feature_names if name in domain.feature_units and domain.feature_units[name] is None], "feature_unit_policy": "require_all_known_required_units; explicitly_unknown_units_are_not_validated", "target": domain.target, "target_unit": domain.target_unit, "supported_horizons_minutes": [domain.horizon_minutes], "uncertainty_capability": "point_only", "transfer_capability": "parameter_residual", "missing_tolerance": "train_only_median; critical_missing_abstain", "constraints": ["causal", "independent_gate", domain.evidence_kind], "runtime": ["python", "scikit-learn"], "parameters": {"alpha": 1.0}, "training_domain": {"asset_id": domain.asset_id, "process": domain.process, "evidence_kind": domain.evidence_kind}, "applicability_domain": {"asset_id": domain.asset_id, "process": domain.process, "evidence_kind": domain.evidence_kind}}


class ModelUnderstandingRole:
    def run(self, domain: DomainContract, scenario: Scenario) -> RoleOutput:
        manifest = model_manifest(domain)
        registry = Registry(models=[manifest])
        units = dict(domain.feature_units)
        if scenario.unit_mismatch:
            units[domain.critical_features[0]] = "wrong_unit"
        task = TaskSpec(f"{domain.domain_id}_{scenario.scenario_id}", domain.domain_id, domain.target, domain.target_unit, domain.horizon_minutes, domain.feature_set_id, domain.feature_names, units, 0, False, dict(domain.feature_semantics), domain.asset_id, domain.process)
        result = registry.check(manifest["model_id"], task)
        return RoleOutput("model_understanding", "compatible" if result.compatible else "block", {"model_id": manifest["model_id"], "compatible": result.compatible, "reasons": list(result.reasons), "target": domain.target, "target_unit": domain.target_unit, "process": domain.process, "asset_id": domain.asset_id, "capability_profile": True, "transfer_capability": manifest["transfer_capability"], "require_feature_units": manifest["require_feature_units"], "require_feature_semantics": manifest["require_feature_semantics"], "unknown_feature_units": manifest["unknown_feature_units"], "feature_unit_policy": manifest["feature_unit_policy"]})


class DiagnosisRole:
    def run(self, tools: NumericalTools) -> RoleOutput:
        evidence = tools.diagnose()
        return RoleOutput("diagnosis", "drift" if evidence["drift"] else "stable", evidence, evidence.get("tool_calls", ["op.residual_monitor"]))


class AdaptationRole:
    def run(self, domain: DomainContract, data, tools=None) -> RoleOutput:
        if tools is not None and hasattr(tools, "adapt"):
            evidence = tools.adapt()
            return RoleOutput("adaptation", evidence["action"], evidence.get("evidence", {}), evidence.get("tool_calls", []))
        critical = [name for name in domain.critical_features if name in data.shadow_X and bool(data.shadow_X[name].isna().all())]
        missing = {name: float(data.shadow_X[name].isna().mean()) for name in domain.feature_names if data.shadow_X[name].isna().any()}
        if critical:
            return RoleOutput("adaptation", "abstain", {"critical_missing": critical, "missing_fraction_by_feature": missing, "substitute_verified": False})
        if missing:
            return RoleOutput("adaptation", "median_imputation", {"missing_fraction_by_feature": missing, "imputer_fit": "training_or_validation_only"}, ["op.median_imputation"])
        return RoleOutput("adaptation", "none", {"missing_fraction_by_feature": {}})


class TransferRole:
    def run(self, tools: NumericalTools, diagnosis: RoleOutput, target_budget: int) -> RoleOutput:
        target_budget = getattr(tools, "target_budget", target_budget)
        if diagnosis.action != "drift":
            return RoleOutput("transfer", "keep", {"reason": "no_drift", "target_budget": target_budget})
        if target_budget <= 0:
            return RoleOutput("transfer", "direct", {"reason": "no_target_labels", "target_budget": 0})
        if getattr(tools, "synthetic_capability_required", False) and not getattr(tools, "capability_enabled", True):
            return RoleOutput("transfer", "direct", {"reason": "synthetic_parameter_transfer_requires_verified_capability", "target_budget": target_budget})
        try:
            tools.fit_candidate()
        except ToolFailure as exc:
            return RoleOutput("transfer", "tool_failure", {"reason": str(exc), "target_budget": target_budget}, ["op.parameter_residual_ridge"])
        info = getattr(tools, "transfer_info", {})
        return RoleOutput("transfer", "candidate", {"target_budget": target_budget, "fit_split": info.get("fit_split", "validation_only"), "candidate_bias": tools.scenario.candidate_bias, **info}, info.get("tool_calls", ["op.parameter_residual_ridge"]))


class EvaluationRole:
    def run(self, tools: NumericalTools) -> tuple[RoleOutput, dict[str, Any]]:
        evidence = tools.shadow()
        decision = tools.gate(evidence)
        summary = {key: value for key, value in evidence.items() if key != "candidate_predictions"}
        summary.update({"candidate_prediction_rows": len(evidence["candidate_predictions"]), "finite": bool(len(evidence["candidate_predictions"]) > 0 and np.isfinite(evidence["candidate_predictions"]).all()), "accepted": decision.accepted, "reasons": list(decision.reasons)})
        return RoleOutput("evaluation", "accept" if decision.accepted else "reject", summary, ["op.shadow_evaluation", "op.candidate_admission"]), evidence


class LifecycleRole:
    def __init__(self, domain: DomainContract, tools: NumericalTools):
        self.manager = LifecycleManager(tools.stable, model_id=domain.model_id or f"{domain.domain_id}_ridge", training_domain={"asset_id": domain.asset_id, "process": domain.process, "rows": len(tools.data.train_y), "evidence_kind": domain.evidence_kind})

    def deploy(self, tools: NumericalTools, evidence: dict[str, Any]) -> RoleOutput:
        self.manager.deploy(tools.candidate, "v1_candidate", {key: value for key, value in evidence.items() if key not in ("candidate_predictions", "stable_predictions")})
        return RoleOutput("lifecycle", "deploy", {"version": self.manager.current_version, "stable_version": self.manager.stable_version}, ["op.version_management"])

    def rollback(self, evidence: dict[str, Any]) -> RoleOutput:
        self.manager.rollback("post_deploy_degradation", evidence)
        return RoleOutput("lifecycle", "rollback", {"version": self.manager.current_version, "reason": "post_deploy_degradation", **evidence}, ["op.rollback_monitor", "op.version_management"])

    def keep(self, reason: str) -> RoleOutput:
        return RoleOutput("lifecycle", "keep", {"version": self.manager.current_version, "reason": reason})
