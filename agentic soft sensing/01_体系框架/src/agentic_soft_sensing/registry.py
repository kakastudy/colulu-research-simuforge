from pathlib import Path
from typing import Any

from .config import load_yaml
from .contracts import CompatibilityResult, TaskSpec


class RegistryError(ValueError):
    pass


def feature_set_features(feature_set_id: str) -> list[str]:
    definition = load_yaml("feature_sets.yaml")["feature_sets"].get(feature_set_id)
    if not definition:
        return []
    if "features" in definition:
        return list(definition["features"])
    return [prefix + variable for prefix in definition.get("prefixes", []) for variable in definition.get("process_variables", [])] + definition.get("derived_features", [])


class Registry:
    """Machine-readable model and operator registry; no LLM is involved in compatibility checks."""

    def __init__(self, models: list[dict[str, Any]] | None = None, operators: list[dict[str, Any]] | None = None):
        model_items = models if models is not None else load_yaml("models.yaml")["models"]
        operator_items = operators if operators is not None else load_yaml("operators.yaml")["operators"]
        if len({item["model_id"] for item in model_items}) != len(model_items):
            raise RegistryError("Duplicate model IDs")
        if len({item["operator_id"] for item in operator_items}) != len(operator_items):
            raise RegistryError("Duplicate operator IDs")
        self.models = {item["model_id"]: dict(item) for item in model_items}
        self.operators = {item["operator_id"]: dict(item) for item in operator_items}
        for item in self.models.values():
            features = feature_set_features(item["feature_set"]) if item["feature_set"] != "any" else item["required_features"]
            item.setdefault("input_schema", {"feature_set": item["feature_set"], "required_features": list(dict.fromkeys(item["required_features"] + features)), "feature_units": item.get("feature_units", {}), "feature_semantics": item.get("feature_semantics", {})})
            item.setdefault("output_schema", {"name": item["target"], "unit": item["target_unit"], "type": "float"})
            item.setdefault("runtime_requirements", item["runtime"])
        for item in self.operators.values():
            item.setdefault("input_schema", item["inputs"])
            item.setdefault("output_schema", item["outputs"])
        self.validate()

    def validate(self) -> None:
        model_required = {"model_id", "version", "model_type", "feature_set", "required_features", "target", "target_unit", "supported_horizons_minutes", "uncertainty_capability", "transfer_capability", "missing_tolerance", "constraints", "runtime", "parameters"}
        operator_required = {"operator_id", "version", "category", "inputs", "outputs", "dependencies", "failure_policy", "constraints"}
        for key, item in self.models.items():
            missing = model_required - set(item)
            if missing:
                raise RegistryError(f"Model {key} missing fields: {sorted(missing)}")
            if key != item["model_id"]:
                raise RegistryError(f"Model key mismatch: {key}")
            if item["feature_set"] != "any" and not feature_set_features(item["feature_set"]):
                raise RegistryError(f"Model {key} refers to unknown feature set {item['feature_set']}")
        for key, item in self.operators.items():
            missing = operator_required - set(item)
            if missing:
                raise RegistryError(f"Operator {key} missing fields: {sorted(missing)}")
            if key != item["operator_id"]:
                raise RegistryError(f"Operator key mismatch: {key}")
            for dependency in item["dependencies"]:
                if dependency not in self.operators:
                    raise RegistryError(f"Operator {key} has unknown dependency {dependency}")

    def model(self, model_id: str) -> dict[str, Any]:
        if model_id not in self.models:
            raise RegistryError(f"Unknown model: {model_id}")
        return self.models[model_id]

    def operator(self, operator_id: str) -> dict[str, Any]:
        if operator_id not in self.operators:
            raise RegistryError(f"Unknown operator: {operator_id}")
        return self.operators[operator_id]

    def check(self, model_id: str, task: TaskSpec) -> CompatibilityResult:
        manifest = self.model(model_id)
        reasons: list[str] = []
        if manifest["target"] != task.target:
            reasons.append(f"target mismatch: {manifest['target']} != {task.target}")
        if manifest["target_unit"] != task.target_unit:
            reasons.append(f"target unit mismatch: {manifest['target_unit']} != {task.target_unit}")
        if task.horizon_minutes not in manifest["supported_horizons_minutes"]:
            reasons.append(f"unsupported horizon: {task.horizon_minutes}")
        if manifest["feature_set"] not in ("any", task.feature_set_id):
            reasons.append(f"feature set mismatch: {manifest['feature_set']} != {task.feature_set_id}")
        declared_domain = manifest.get("applicability_domain") or manifest.get("training_domain") or {}
        if isinstance(declared_domain, dict):
            for field in ("asset_id", "process"):
                expected = declared_domain.get(field)
                provided = getattr(task, field)
                if not expected or expected == provided:
                    continue
                if not provided:
                    reasons.append(f"domain {field} not provided for manifest scope: {expected}")
                    continue
                authorization = task.domain_authorization or {}
                authorized = (authorization.get("verified") is True and authorization.get(field) == provided and bool(authorization.get("evidence")))
                list_key = "authorized_asset_ids" if field == "asset_id" else "authorized_processes"
                listed = declared_domain.get(list_key) or []
                if not authorized and provided not in listed:
                    reasons.append(f"domain {field} mismatch without authorization: {expected} != {provided}")
        available = set(task.available_features)
        required = list(manifest["required_features"])
        if manifest["feature_set"] != "any":
            required += feature_set_features(manifest["feature_set"])
        for feature in dict.fromkeys(required):
            if feature not in available:
                reasons.append(f"missing required feature: {feature}")
        declared_units = manifest.get("feature_units", {})
        if manifest.get("require_feature_units", False):
            for feature in dict.fromkeys(required):
                if feature not in declared_units:
                    reasons.append(f"missing manifest unit declaration for feature: {feature}")
        for feature, expected_unit in declared_units.items():
            if expected_unit is None:
                continue
            provided = task.feature_units.get(feature)
            if feature in task.feature_units and provided not in (None, expected_unit):
                reasons.append(f"unit mismatch for {feature}: {provided} != {expected_unit}")
            if manifest.get("require_feature_units", False) and feature in required and provided is None:
                reasons.append(f"missing unit for feature: {feature}")
        for feature, expected_semantic in manifest.get("feature_semantics", {}).items():
            if expected_semantic is None:
                continue
            provided = task.feature_semantics.get(feature)
            if feature in task.feature_semantics and provided not in (None, expected_semantic):
                reasons.append(f"semantic mismatch for {feature}: {provided} != {expected_semantic}")
            if manifest.get("require_feature_semantics", False) and feature in required and provided is None:
                reasons.append(f"missing semantic for feature: {feature}")
        return CompatibilityResult(model_id=model_id, compatible=not reasons, reasons=tuple(reasons))

    def compatible(self, task: TaskSpec) -> list[CompatibilityResult]:
        return [self.check(model_id, task) for model_id in self.models]

    def snapshot(self) -> dict[str, Any]:
        return {"models": self.models, "operators": self.operators}
