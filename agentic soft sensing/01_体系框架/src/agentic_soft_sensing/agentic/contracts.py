import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any


ROLES = ("model_understanding", "diagnosis", "adaptation", "transfer", "evaluation", "lifecycle")
TRANSFER_POLICIES = ("keep", "direct", "conservative_validation", "validation_best")
ADAPTATION_POLICIES = ("none", "risk_aware", "median", "knn", "abstain")


@dataclass(frozen=True)
class TaskRequest:
    data_origin: str
    objective: str = "safe_soft_sensing_orchestration"
    drift: str = "unknown"
    missing: str = "unknown"
    target_labels: str = "unknown"
    feedback_code: str | None = None

    def payload(self) -> dict[str, Any]:
        """Only this allowlisted payload may leave the process; never include observations from real data."""
        if self.objective != "safe_soft_sensing_orchestration":
            raise ValueError("Only the generic orchestration objective may leave the process")
        if self.drift not in ("yes", "no", "unknown") or self.missing not in ("none", "critical", "noncritical", "unknown") or self.target_labels not in ("yes", "no", "unknown"):
            raise ValueError("Only allowlisted synthetic state flags may leave the process")
        if self.data_origin == "synthetic":
            payload = {"data_origin": "synthetic", "objective": "safe_soft_sensing_orchestration", "drift": self.drift, "missing": self.missing, "target_labels": self.target_labels}
        elif self.data_origin == "real":
            payload = {"data_origin": "real", "objective": "safe_soft_sensing_orchestration", "observations": "not_shared"}
        else:
            raise ValueError("Task data_origin must be synthetic or real")
        if self.feedback_code in ("tool_failed", "invalid_plan"):
            payload["feedback_code"] = self.feedback_code
        return payload

    def cache_key(self) -> str:
        return hashlib.sha256(json.dumps(self.payload(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


@dataclass
class AgentPlan:
    transfer_policy: str
    adaptation_policy: str
    roles: tuple[str, ...] = ROLES
    gate_required: bool = True
    rollback_required: bool = True
    fallback: str = "keep_current"
    source: str = "rules"
    status: str = "valid"
    request_key: str | None = None
    raw_response: str | None = None
    elapsed_seconds: float = 0.0
    attempts: int | None = None
    usage: dict[str, int] | None = None
    response_model: str | None = None
    cache_hit: bool = False
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["roles"] = list(self.roles)
        return value


@dataclass(frozen=True)
class AblationConfig:
    variant: str = "A0_full"
    capability_profile: bool = True
    feature_knowledge: bool = True
    transfer_agent: bool = True
    adaptation_agent: bool = True
    evaluation_gate: bool = True
    uncertainty: bool = True
    rollback: bool = True
    planning_only: bool = False
    strong_rules: bool = False
    hybrid_consensus: bool = False

    @classmethod
    def from_variant(cls, variant: str) -> "AblationConfig":
        base = {"variant": variant}
        if variant == "A1_no_capability": base["capability_profile"] = False
        elif variant == "A2_no_feature_knowledge": base["feature_knowledge"] = False
        elif variant == "A3_no_transfer_agent": base["transfer_agent"] = False
        elif variant == "A4_no_adaptation_agent": base["adaptation_agent"] = False
        elif variant == "A5_no_gate": base["evaluation_gate"] = False
        elif variant == "A6_no_uncertainty": base["uncertainty"] = False
        elif variant == "A7_no_rollback": base["rollback"] = False
        elif variant == "A8_rules": base["strong_rules"] = True
        elif variant == "A9_planning_only": base["planning_only"] = True
        elif variant not in ("A0_full", "A0_optimized"): raise ValueError(f"Unknown agentic ablation: {variant}")
        return cls(**base)


@dataclass
class AgentState:
    phase: str = "observe"
    action: str = "keep"
    feedback: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    tool_failures: list[str] = field(default_factory=list)
