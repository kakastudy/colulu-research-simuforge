import time
from typing import Any

from ..config import load_yaml
from ..registry import Registry
from .llm import OptionalLLMPlanner


METHODS = ["O0_name", "O1_single_tool", "O2_rules", "O3_agent"]


def dependency_closure(operator_id: str, registry: Registry) -> list[str]:
    if operator_id not in registry.operators:
        return []
    result = []
    def visit(key):
        if key in result:
            return
        for dependency in registry.operator(key)["dependencies"]:
            visit(dependency)
        result.append(key)
    visit(operator_id)
    return result


def _name_match(task: dict[str, Any], registry: Registry) -> str | None:
    scores = []
    for key, item in registry.operators.items():
        text = (key + " " + item["category"] + " " + " ".join(item["inputs"]) + " " + " ".join(item["outputs"])).lower()
        score = sum(word.lower() in text for word in task["keywords"])
        scores.append((score, key))
    scores.sort(key=lambda item: (-item[0], item[1]))
    return scores[0][1] if scores and scores[0][0] else None


def _agent_operator(task: dict[str, Any], registry: Registry) -> list[str]:
    state = task["state"]
    if state.get("mechanism") == "structural":
        selected = "op.dynamic_feature_subset"
    elif state.get("mechanism") == "mcar":
        selected = "op.knn_imputation" if state.get("missing_ratio", 0) >= 0.20 else "op.median_imputation"
    elif state.get("requires_interval"):
        selected = "op.validation_residual_interval"
    elif state.get("drift"):
        selected = "op.drift_detection"
    elif state.get("event") == "sensor_bias":
        selected = "op.zscore_anomaly"
    elif state.get("event") == "sensor_stuck":
        selected = "op.stuck_sensor_detection"
    elif state.get("event") == "target_shift":
        selected = "op.residual_monitor"
    else:
        selected = task["rule_operator"]
    if selected not in registry.operators:
        return []
    plan = dependency_closure(selected, registry)
    if state.get("requires_verification") and "op.output_validation" not in plan:
        plan.append("op.output_validation")
    return plan


def literal_operator_selection(task: dict[str, Any], registry: Registry, client) -> dict[str, Any]:
    planner = OptionalLLMPlanner(client)
    allowed = load_yaml("phase4_operators.yaml").get("benchmark_tools", list(registry.operators))
    candidates = [key for key in registry.operators if key in allowed]
    catalog = [{"operator_id": key, "category": item["category"], "inputs": item["inputs"], "outputs": item["outputs"], "dependencies": item["dependencies"], "constraints": item.get("constraints", [])} for key, item in registry.operators.items() if key in candidates]
    context = {"task_state": task.get("state", {}), "operator_catalog": catalog}
    if task.get("policy_hint"):
        context["selection_policy"] = task["policy_hint"]
    answer = planner.plan(task["description"], candidates, context=context)
    selected = answer.get("selected")
    plan = dependency_closure(selected, registry) if selected else []
    if selected and task.get("state", {}).get("requires_verification") and "op.output_validation" not in plan:
        plan.append("op.output_validation")
    valid = all(item in registry.operators for item in plan)
    dependency_complete = bool(plan) and all(dep in plan for item in plan if item in registry.operators for dep in registry.operator(item)["dependencies"])
    return {"task_id": task["task_id"], "variant": "A8_literal_llm", "selected": selected, "plan": plan, "expected": task["expected"], "plan_correct": bool(plan) and set(plan) == set(task["expected"]), "dependency_complete": dependency_complete, "invalid_tool_calls": int(not valid), "planned_tool_calls": len(plan), "status": answer["status"], "format_exact": answer.get("format_exact"), "raw_response": answer.get("raw_response"), "error_code": answer.get("error_code"), "error": answer.get("error"), "error_details": answer.get("error_details"), "planning_seconds": answer.get("elapsed_seconds", 0.0), "attempts": answer.get("attempts"), "retry_wait_seconds": answer.get("retry_wait_seconds"), "usage": answer.get("usage"), "response_model": answer.get("response_model")}


def literal_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tasks = len(rows)
    completed = sum(row["status"] == "completed" for row in rows)
    valid = sum(bool(row.get("plan")) and not row.get("invalid_tool_calls", 0) for row in rows)
    correct = sum(bool(row.get("plan_correct")) for row in rows)
    usage = [row["usage"]["total_tokens"] for row in rows if isinstance(row.get("usage"), dict) and isinstance(row["usage"].get("total_tokens"), int)]
    attempts = [row["attempts"] for row in rows if isinstance(row.get("attempts"), int)]
    waits = [wait for row in rows for wait in (row.get("retry_wait_seconds") or []) if isinstance(wait, (int, float))]
    return {"tasks": tasks, "completed": completed, "errors": sum(row["status"] in ("error", "invalid_response") for row in rows), "invalid_selections": sum(row["status"] == "invalid_selection" for row in rows), "valid_plans": valid, "plan_correct": correct, "plan_correct_rate": correct / tasks if tasks else None, "completed_rate": completed / tasks if tasks else None, "mean_planning_seconds": sum(row.get("planning_seconds", 0.0) for row in rows) / tasks if tasks else None, "total_tokens": sum(usage) if usage else None, "usage_reported_tasks": len(usage), "request_attempts": sum(attempts) if attempts else None, "retry_wait_seconds": sum(waits) if waits else 0.0, "execution_success_rate": sum(bool(row.get("execution_success")) for row in rows) / tasks if tasks and all("execution_success" in row for row in rows) else None}


def operator_benchmark(registry: Registry, client=None) -> dict[str, Any]:
    tasks = load_yaml("phase4_operators.yaml")["tasks"]
    rows = []
    for task in tasks:
        for method in METHODS:
            start = time.perf_counter()
            if method == "O0_name":
                selected = _name_match(task, registry)
                plan = [selected] if selected else []
            elif method == "O1_single_tool":
                plan = [task["single_tool"]]
            elif method == "O2_rules":
                plan = dependency_closure(task["rule_operator"], registry)
                if task["state"].get("requires_verification") and "op.output_validation" not in plan:
                    plan.append("op.output_validation")
            else:
                plan = _agent_operator(task, registry)
            elapsed = time.perf_counter() - start
            expected = task["expected"]
            valid = all(item in registry.operators for item in plan)
            dependency_complete = all(dep in plan for item in plan if item in registry.operators for dep in registry.operator(item)["dependencies"])
            rows.append({"task_id": task["task_id"], "method": method, "selected": plan, "expected": expected, "selection_correct": set(plan) == set(expected), "expected_operator_retrieved": all(item in plan for item in expected), "dependency_complete": dependency_complete, "invalid_tool_calls": int(not valid), "tool_calls": len(plan), "elapsed_seconds": elapsed})
    summary = []
    for method in METHODS:
        subset = [row for row in rows if row["method"] == method]
        summary.append({"method": method, "tasks": len(subset), "selection_correct_rate": sum(row["selection_correct"] for row in subset) / len(subset), "expected_operator_retrieval_rate": sum(row["expected_operator_retrieved"] for row in subset) / len(subset), "dependency_complete_rate": sum(row["dependency_complete"] for row in subset) / len(subset), "invalid_tool_call_rate": sum(row["invalid_tool_calls"] for row in subset) / len(subset), "mean_tool_calls": sum(row["tool_calls"] for row in subset) / len(subset), "mean_elapsed_seconds": sum(row["elapsed_seconds"] for row in subset) / len(subset)})
    literal = [literal_operator_selection(task, registry, client) for task in tasks] if client is not None else []
    return {"tasks": tasks, "rows": rows, "summary": summary, "llm": {"status": OptionalLLMPlanner(client).status(), "literal_comparison": literal, "summary": literal_summary(literal)}}
