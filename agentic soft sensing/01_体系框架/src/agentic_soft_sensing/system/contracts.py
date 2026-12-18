from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class DomainContract:
    domain_id: str
    process: str
    asset_id: str
    target: str
    target_unit: str
    horizon_minutes: int
    feature_names: tuple[str, ...]
    feature_units: dict[str, str | None]
    feature_semantics: dict[str, str]
    critical_features: tuple[str, ...]
    physical_bounds: tuple[float, float]
    evidence_kind: str = "synthetic_contract_fixture"
    feature_set_id: str = "any"
    model_id: str | None = None

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "DomainContract":
        return cls(cfg["domain_id"], cfg["process"], cfg["asset_id"], cfg["target"], cfg["target_unit"], cfg["horizon_minutes"], tuple(cfg["feature_names"]), dict(cfg["feature_units"]), dict(cfg["feature_semantics"]), tuple(cfg["critical_features"]), tuple(cfg["physical_bounds"]), cfg.get("evidence_kind", "synthetic_contract_fixture"), cfg.get("feature_set_id", "any"), cfg.get("model_id"))


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    drift: bool
    missing: str
    candidate_bias: float
    shadow_labels_available: bool
    expected_action: str | None = None
    tool_failure: str | None = None
    post_deploy_reversion: bool = False
    unit_mismatch: bool = False
    shadow_rows: int | None = None

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "Scenario":
        return cls(cfg["id"], bool(cfg.get("drift", False)), cfg.get("missing", "none"), float(cfg.get("candidate_bias", 0.0)), bool(cfg.get("shadow_labels_available", True)), cfg.get("expected_action"), cfg.get("tool_failure"), bool(cfg.get("post_deploy_reversion", False)), bool(cfg.get("unit_mismatch", False)), cfg.get("shadow_rows"))


@dataclass
class RoleOutput:
    role: str
    action: str
    evidence: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"role": self.role, "action": self.action, "evidence": self.evidence, "tool_calls": self.tool_calls}


class DataBundle(Protocol):
    train_X: Any
    train_y: Any
    validation_X: Any
    validation_y: Any
    shadow_X: Any
    shadow_y: Any
    test_X: Any
    test_y: Any
    times: dict[str, Any]


class ToolProvider(Protocol):
    stable: Any
    candidate: Any
    calls: list[dict[str, Any]]
    domain: Any
    scenario: Any
    data: Any
    policy: dict[str, Any]

    def diagnose(self) -> dict[str, Any]: ...
    def adapt(self) -> dict[str, Any]: ...
    def fit_candidate(self) -> Any: ...
    def shadow(self) -> dict[str, Any]: ...
    def gate(self, evidence: dict[str, Any]) -> Any: ...
    def monitor(self) -> dict[str, Any]: ...
    def predict(self, model: Any, X: Any) -> Any: ...
