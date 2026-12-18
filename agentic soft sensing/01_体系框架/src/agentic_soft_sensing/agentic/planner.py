import json
import time
from typing import Any, Callable

from ..intelligence.llm import LLMError
from .contracts import ADAPTATION_POLICIES, TRANSFER_POLICIES, AgentPlan, TaskRequest


class PlanValidationError(ValueError):
    pass


def _validate(payload: dict[str, Any]) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise PlanValidationError("plan must be a JSON object")
    unknown = set(payload) - {"transfer_policy", "adaptation_policy", "gate_required", "rollback_required", "fallback"}
    if unknown:
        raise PlanValidationError("unknown plan fields: " + ", ".join(sorted(unknown)))
    transfer = payload.get("transfer_policy")
    adaptation = payload.get("adaptation_policy")
    if transfer not in TRANSFER_POLICIES:
        raise PlanValidationError("invalid transfer_policy")
    if adaptation not in ADAPTATION_POLICIES:
        raise PlanValidationError("invalid adaptation_policy")
    if payload.get("gate_required", True) is not True or payload.get("rollback_required", True) is not True:
        raise PlanValidationError("safety constraints cannot be disabled by the planner")
    if payload.get("fallback", "keep_current") != "keep_current":
        raise PlanValidationError("fallback must be keep_current")
    return transfer, adaptation


def _decode(text: str) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        raise PlanValidationError("empty plan response")
    value = text.strip()
    if value.startswith("```"):
        value = value.strip("`")
        if value.startswith("json"):
            value = value[4:].lstrip()
    try:
        payload = json.loads(value)
    except (json.JSONDecodeError, TypeError):
        raise PlanValidationError("invalid JSON plan") from None
    return payload


class RulePlanner:
    """Strong deterministic baseline; it has the same interface as the literal planner."""

    def plan(self, request: TaskRequest) -> AgentPlan:
        if request.feedback_code == "tool_failed":
            transfer = "keep"
        elif request.drift == "yes":
            transfer = "conservative_validation" if request.target_labels != "no" else "direct"
        elif request.drift == "no":
            transfer = "keep"
        else:
            transfer = "conservative_validation"
        adaptation = "abstain" if request.missing == "critical" else ("risk_aware" if request.missing in ("noncritical", "unknown") else "none")
        return AgentPlan(transfer, adaptation, source="rules", status="valid", request_key=request.cache_key())

    def replan(self, request: TaskRequest, feedback_code: str) -> AgentPlan:
        return self.plan(TaskRequest(request.data_origin, request.objective, request.drift, request.missing, request.target_labels, feedback_code))


class LLMPlanner:
    """Literal LLM proposes policies only; it cannot approve deployment or access real observations."""

    def __init__(self, client: Callable[[str], str], fallback: RulePlanner | None = None, cache: bool = True):
        self.client = client
        self.fallback = fallback or RulePlanner()
        self.cache_enabled = cache
        self.cache: dict[str, AgentPlan] = {}
        self.calls: list[dict[str, Any]] = []

    def _prompt(self, request: TaskRequest) -> str:
        return (
            "You are a planning module for a soft-sensing system. Propose a safe workflow policy, not a numerical prediction or deployment approval. "
            "Return one JSON object only, with exactly transfer_policy and adaptation_policy. "
            "transfer_policy must be one of: keep, direct, conservative_validation, validation_best. "
            "adaptation_policy must be one of: none, risk_aware, median, knn, abstain. "
            "Independent evaluation gate and rollback are mandatory and fixed (gate_required=true, rollback_required=true); never disable them. "
            "If evidence is insufficient, the local fallback is keep_current. For critical missing inputs without a verified substitute, prefer abstain. "
            "For drift with target labels, prefer conservative_validation; for no drift, prefer keep. When drift is unknown, propose conservative_validation and let local diagnosis decide whether to execute. After tool_failed feedback, prefer keep. "
            "Do not output explanations, tool calls, or a plan to deploy. "
            "Task context (allowlisted, no industrial observations): " + json.dumps(request.payload(), sort_keys=True, separators=(",", ":"))
        )

    def plan(self, request: TaskRequest) -> AgentPlan:
        key = request.cache_key()
        if self.cache_enabled and key in self.cache:
            prior = self.cache[key]
            cached = AgentPlan(**{**prior.to_dict(), "roles": tuple(prior.roles), "cache_hit": True})
            return cached
        prompt = self._prompt(request)
        start = time.perf_counter()
        try:
            text = self.client(prompt)
            if hasattr(self.client, "redact"):
                text = self.client.redact(text)
            transfer, adaptation = _validate(_decode(text))
            plan = AgentPlan(transfer, adaptation, source="llm", status="valid", request_key=key, raw_response=text[:1000], elapsed_seconds=time.perf_counter() - start, attempts=getattr(self.client, "last_attempts", None), usage=getattr(self.client, "last_usage", None), response_model=getattr(self.client, "last_response_model", None))
        except (PlanValidationError, LLMError) as exc:
            plan = self.fallback.plan(request)
            plan.source = "rules_fallback"
            plan.status = "fallback_invalid" if isinstance(exc, PlanValidationError) else "fallback_error"
            plan.elapsed_seconds = time.perf_counter() - start
            plan.attempts = getattr(self.client, "last_attempts", None)
            plan.usage = getattr(self.client, "last_usage", None)
            plan.response_model = getattr(self.client, "last_response_model", None)
            plan.diagnostics = {"error_code": getattr(exc, "code", "invalid_plan"), "error": str(exc)}
        except Exception:
            plan = self.fallback.plan(request)
            plan.source = "rules_fallback"
            plan.status = "fallback_error"
            plan.elapsed_seconds = time.perf_counter() - start
            plan.diagnostics = {"error_code": "client_error", "error": "injected planner failed"}
        if self.cache_enabled:
            self.cache[key] = plan
        self.calls.append({"request_key": key, "payload": request.payload(), "source": plan.source, "status": plan.status, "elapsed_seconds": plan.elapsed_seconds, "attempts": plan.attempts, "usage": plan.usage, "response_model": plan.response_model, "diagnostics": plan.diagnostics})
        return plan

    def replan(self, request: TaskRequest, feedback_code: str) -> AgentPlan:
        return self.plan(TaskRequest(request.data_origin, request.objective, request.drift, request.missing, request.target_labels, feedback_code))


class HybridPlanner:
    """LLM proposal with a strong-rule consensus override on safety-critical disagreements."""

    def __init__(self, literal: LLMPlanner | RulePlanner):
        self.literal = literal
        self.rules = RulePlanner()

    def plan(self, request: TaskRequest) -> AgentPlan:
        proposed = self.literal.plan(request)
        baseline = self.rules.plan(request)
        override = proposed.transfer_policy != baseline.transfer_policy or proposed.adaptation_policy != baseline.adaptation_policy
        if not override:
            return proposed
        result = AgentPlan(**{**baseline.to_dict(), "roles": tuple(baseline.roles)})
        result.source = "hybrid_consensus"
        result.status = "consensus_override"
        result.request_key = request.cache_key()
        result.diagnostics = {"literal_transfer": proposed.transfer_policy, "literal_adaptation": proposed.adaptation_policy, "rule_transfer": baseline.transfer_policy, "rule_adaptation": baseline.adaptation_policy, "literal_source": proposed.source}
        result.elapsed_seconds = proposed.elapsed_seconds
        result.attempts = proposed.attempts
        result.usage = proposed.usage
        result.response_model = proposed.response_model
        return result

    def replan(self, request: TaskRequest, feedback_code: str) -> AgentPlan:
        return self.plan(TaskRequest(request.data_origin, request.objective, request.drift, request.missing, request.target_labels, feedback_code))
