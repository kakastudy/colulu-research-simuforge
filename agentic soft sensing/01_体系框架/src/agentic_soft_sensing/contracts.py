from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    semantic_id: str
    unit: str | None
    required: bool = True
    source: str = "derived"


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    dataset_id: str
    target: str
    target_unit: str
    horizon_minutes: int
    feature_set_id: str
    available_features: tuple[str, ...]
    feature_units: dict[str, str | None] = field(default_factory=dict)
    label_release_lag_minutes: int = 0
    allow_deployment: bool = False
    feature_semantics: dict[str, str] = field(default_factory=dict)
    asset_id: str | None = None
    process: str | None = None
    domain_authorization: dict[str, Any] | None = None


@dataclass(frozen=True)
class CompatibilityResult:
    model_id: str
    compatible: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class GateDecision:
    accepted: bool
    reasons: tuple[str, ...]
    action: str


@dataclass
class ModelCard:
    model_id: str
    version: str
    manifest: dict[str, Any]
    training_domain: dict[str, Any]
    applicability_domain: dict[str, Any]
    evaluation_history: list[dict[str, Any]] = field(default_factory=list)
    artifact: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunContext:
    run_id: str
    phase: str
    dataset_id: str
    seed: int
    output_dir: str
