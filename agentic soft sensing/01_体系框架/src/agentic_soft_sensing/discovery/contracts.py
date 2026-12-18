"""Versioned contracts for the 2.0 discovery track."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Budget:
    max_feature_candidates: int = 48
    max_model_trials: int = 12
    max_feature_count: int = 96
    max_seconds: float = 900.0
    target_label_budget: int | None = None

    def __post_init__(self):
        if min(self.max_feature_candidates, self.max_model_trials, self.max_feature_count) < 1:
            raise ValueError("Discovery budgets must be positive")
        if self.max_seconds <= 0 or (self.target_label_budget is not None and self.target_label_budget < 0):
            raise ValueError("Invalid time or target-label budget")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Hypothesis:
    id: str
    rationale: str
    feature_groups: tuple[str, ...] = ()
    model_hints: tuple[str, ...] = ()
    evidence: dict[str, Any] = field(default_factory=dict)
    source: str = "rules"

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "feature_groups": list(self.feature_groups), "model_hints": list(self.model_hints)}


@dataclass(frozen=True)
class CandidateSpec:
    id: str
    feature_set: str
    model: str
    params: dict[str, Any] = field(default_factory=dict)
    strategy: str = "fixed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OperatorSpec:
    id: str
    version: str
    description: str
    dependencies: tuple[str, ...]
    causal: bool = True
    unit: str | None = None
    knowledge_source: str = "derived_from_declared_schema"

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "dependencies": list(self.dependencies)}


@dataclass(frozen=True)
class CapabilityAsset:
    capability_id: str
    version: str
    observation: dict[str, Any]
    feature: dict[str, Any]
    model: dict[str, Any]
    operator: dict[str, Any]
    process_knowledge: dict[str, Any]
    strategy: dict[str, Any]
    evidence: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TransferContract:
    asset_id: str
    process: str
    target_unit: str
    horizon_minutes: int
    available_features: tuple[str, ...]
    feature_units: dict[str, str | None]
    target_labels: int = 0
    same_asset: bool = False
    same_process: bool = False
    cross_asset_authorized: bool = False
    reconstructable_features: tuple[str, ...] = ()
    imputable_features: tuple[str, ...] = ()


TRANSFER_ORDER = ("direct_transfer", "input_adaptation", "feature_reconstruction", "model_adaptation", "model_reconstruction", "reject_fallback")
