"""2.0 role orchestration: deterministic local graph or optional LangGraph."""

import importlib.util
import json
import time
from typing import Any, Callable, TypedDict

from .contracts import Budget, Hypothesis


class DiscoveryState(TypedDict, total=False):
    payload: dict[str, Any]
    trace: list[dict[str, Any]]


ROLE_ORDER = ("orchestrator", "data_intelligence", "predictability", "process_knowledge", "feature_discovery", "model_architect", "capability", "adaptation", "runtime", "independent_validator")


def available_backends() -> dict[str, bool]:
    return {"local": True, "langgraph": importlib.util.find_spec("langgraph") is not None}


class DiscoveryWorkflow:
    """Runs allowlisted role functions; independent validation is never planner-controlled."""

    def __init__(self, roles: dict[str, Callable[[dict[str, Any]], dict[str, Any]]], backend: str = "auto", order: tuple[str, ...] = ROLE_ORDER):
        if backend not in ("auto", "local", "langgraph"):
            raise ValueError("backend must be auto, local or langgraph")
        self.backend = ("langgraph" if available_backends()["langgraph"] else "local") if backend == "auto" else backend
        if self.backend == "langgraph" and not available_backends()["langgraph"]:
            raise RuntimeError("LangGraph is not installed; install agentic-soft-sensing[orchestration] or use --backend local")
        self.roles = roles
        self.order = tuple(name for name in order if name in roles)
        if "independent_validator" not in roles:
            raise ValueError("Independent validator is mandatory")
        if "independent_validator" not in self.order:
            raise ValueError("Independent validator must be in the execution order")
        if self.order[-1] != "independent_validator":
            raise ValueError("Independent validator must run last, after adaptation and runtime")

    def _node(self, name: str):
        def call(state: DiscoveryState):
            payload = dict(state.get("payload", {})); trace = list(state.get("trace", []))
            if payload.get("error") and name != "independent_validator":
                trace.append({"node": name, "status": "skipped_after_failure"})
                return {"payload": payload, "trace": trace}
            start = time.perf_counter()
            try:
                update = self.roles[name](payload)
                if not isinstance(update, dict):
                    raise TypeError(f"Role {name} must return a mapping")
                payload.update(update)
                trace.append({"node": name, "status": "ok", "elapsed_seconds": time.perf_counter() - start})
            except Exception as exc:
                payload["error"] = {"node": name, "type": type(exc).__name__, "message": str(exc)}
                trace.append({"node": name, "status": "error", "elapsed_seconds": time.perf_counter() - start, "error": str(exc)})
            return {"payload": payload, "trace": trace}
        return call

    def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        state: DiscoveryState = {"payload": dict(payload), "trace": []}
        if self.backend == "local":
            for name in self.order:
                state = self._node(name)(state)
        else:
            from langgraph.graph import END, START, StateGraph
            graph = StateGraph(DiscoveryState)
            for name in self.order:
                graph.add_node(name, self._node(name))
            graph.add_edge(START, self.order[0])
            for left, right in zip(self.order, self.order[1:]):
                graph.add_edge(left, right)
            graph.add_edge(self.order[-1], END)
            state = graph.compile().invoke(state)
        return {**state["payload"], "trace": state["trace"], "backend": self.backend}


class RuleHypothesisPlanner:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def propose(self, diagnostics: dict[str, Any]) -> list[Hypothesis]:
        if not self.enabled:
            return []
        allowed = {"H_label_dynamics", "H_sensor_lag", "H_sensor_rolling", "H_process_knowledge", "H_keep_baseline"}
        rows = []
        for item in diagnostics.get("hypotheses", []):
            if item.get("id") in allowed:
                rows.append(Hypothesis(item["id"], item.get("rationale", ""), tuple(item.get("feature_groups", [])), tuple(item.get("model_hints", [])), item.get("evidence", {}), "rules"))
        return rows


class LLMHypothesisPlanner:
    """Optional literal proposal; receives only sanitized aggregate diagnostics, never rows/labels."""

    def __init__(self, client: Callable[[str], str], fallback: RuleHypothesisPlanner | None = None):
        self.client = client; self.fallback = fallback or RuleHypothesisPlanner(); self.calls = []

    def propose(self, diagnostics: dict[str, Any]) -> list[Hypothesis]:
        allowed = {"H_label_dynamics", "H_sensor_lag", "H_sensor_rolling", "H_process_knowledge", "H_keep_baseline"}
        groups = {"label_history", "sensor_lag", "sensor_rolling", "process"}
        models = {"ridge", "pls", "extra_trees", "hist_gradient"}
        safe = {"warnings": diagnostics.get("warnings", []), "hypothesis_ids": [h.get("id") for h in diagnostics.get("hypotheses", []) if h.get("id") in allowed], "residual_lag1": diagnostics.get("residual", {}).get("autocorrelation", {}).get("1"), "data_origin": "aggregate_only"}
        prompt = ("Propose feature/model hypotheses for industrial soft sensing. Return only JSON with hypothesis_ids, feature_groups, model_hints. "
                  "Use only these IDs: " + ",".join(sorted(allowed)) + ". Feature groups: " + ",".join(sorted(groups)) + ". Models: " + ",".join(sorted(models)) + ". "
                  "Independent validation is mandatory and cannot be disabled. No industrial rows or labels are provided. Context: " + json.dumps(safe, sort_keys=True))
        try:
            text = self.client(prompt)
            parsed = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
            if not isinstance(parsed, dict) or set(parsed) - {"hypothesis_ids", "feature_groups", "model_hints"}:
                raise ValueError("invalid proposal fields")
            ids = parsed.get("hypothesis_ids", []); fg = parsed.get("feature_groups", []); mh = parsed.get("model_hints", [])
            if not isinstance(ids, list) or not isinstance(fg, list) or not isinstance(mh, list) or not set(ids).issubset(allowed) or not set(fg).issubset(groups) or not set(mh).issubset(models):
                raise ValueError("proposal outside allowlist")
            rows = [Hypothesis(i, "literal proposal; locally validated", tuple(fg), tuple(mh), {}, "llm") for i in ids]
            self.calls.append({"source": "llm", "status": "valid", "safe_payload": safe})
            return rows or self.fallback.propose(diagnostics)
        except Exception as exc:
            self.calls.append({"source": "rules_fallback", "status": "invalid_or_error", "error": str(exc), "safe_payload": safe})
            return self.fallback.propose(diagnostics)


def enforce_budget(specs, budget: Budget) -> list:
    if len(specs) > budget.max_model_trials:
        return specs[:budget.max_model_trials]
    return specs


def independent_gate(candidate: dict[str, Any] | None, baseline: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    if candidate is None:
        return {"decision": "keep_baseline", "reasons": ["no_candidate"], "deployment_allowed": False}
    pred = candidate.get("validation_predictions")
    if pred is None or len(pred) < int(cfg.get("min_rows", 100)) or not all(__import__("math").isfinite(float(x)) for x in pred):
        return {"decision": "keep_baseline", "reasons": ["invalid_or_insufficient_shadow_evidence"], "deployment_allowed": False}
    if any(float(x) < cfg.get("physical_min", 0) or float(x) > cfg.get("physical_max", 5) for x in pred):
        return {"decision": "keep_baseline", "reasons": ["physical_range_violation"], "deployment_allowed": False}
    margin = float(cfg.get("min_validation_improvement", .005))
    if candidate["validation"]["rmse"] > baseline["validation"]["rmse"] * (1 - margin):
        return {"decision": "keep_baseline", "reasons": ["validation_margin_not_met"], "deployment_allowed": False}
    return {"decision": "shadow_only", "reasons": ["validation_margin_met", "production_deployment_not_authorized"], "deployment_allowed": False}
