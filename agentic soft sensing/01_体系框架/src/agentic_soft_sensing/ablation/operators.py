import time
from typing import Any

import numpy as np
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from ..config import load_yaml
from ..intelligence.llm import OptionalLLMPlanner
from ..intelligence.operators import _agent_operator, dependency_closure, literal_operator_selection, literal_summary
from ..lifecycle.gate import OutputGate
from ..registry import Registry
from ..transfer.retrieval import _retrieve


class ToolHarness:
    def __init__(self):
        self.reference = np.array([[0.0, 0.0], [1.0, 1.0], [2.0, 1.5], [3.0, 2.0], [4.0, 3.0]])
        self.sample = np.array([[1.0, np.nan], [2.0, 1.0], [3.0, np.nan]])
        self.scaler = StandardScaler().fit(self.reference)
        self.context: dict[str, Any] = {}

    def execute(self, operator: str) -> Any:
        if operator == "op.standard_scaling":
            value = self.scaler.transform(self.sample); self.context["scaled"] = value; return value
        if operator == "op.median_imputation":
            value = SimpleImputer(strategy="median").fit_transform(self.sample); self.context["imputed"] = value; return value
        if operator == "op.knn_imputation":
            value = KNNImputer(n_neighbors=2).fit(self.scaler.transform(self.reference)).transform(self.scaler.transform(self.sample)); self.context["imputed"] = value; return value
        if operator == "op.dynamic_feature_subset":
            model = Ridge(alpha=1.0).fit(self.reference[:, [0]], np.array([.2, .3, .4, .5, .6])); value = model.predict(self.sample[:, [0]]); self.context["prediction"] = value; return value
        if operator == "op.validation_residual_interval":
            value = float(np.quantile(np.abs(np.array([.1, .2, .3, .4])), .9, method="higher")); self.context["interval"] = value; return value
        if operator == "op.zscore_anomaly":
            value = np.abs((self.sample[:, 0] - self.reference[:, 0].mean()) / self.reference[:, 0].std()); self.context["z"] = value; return value
        if operator == "op.stuck_sensor_detection":
            value = float(np.std(np.ones(8))); self.context["stuck"] = value; return value
        if operator == "op.residual_monitor":
            value = float(np.mean(np.array([.1, .2, .3]))); self.context["residual"] = value; return value
        if operator == "op.drift_detection":
            value = bool(np.max(self.context.get("z", np.array([0.]))) > 1.0 or self.context.get("residual", 0) > .25); self.context["drift"] = value; return value
        if operator == "op.output_validation":
            value = self.context.get("prediction", np.array([.4, .5, .6])); decision = OutputGate.validate(value, len(value), (0.0, 5.0)); self.context["gate"] = decision.accepted; return bool(decision.accepted)
        raise ValueError(f"Unsupported E6 operator: {operator}")


def retrieval_benchmark(registry: Registry) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tasks = load_yaml("e1_tasks.yaml")["tasks"]
    rows = []
    for task in tasks:
        expected = set(task["expected_models"])
        for variant, method in (("A0_full", "M4_capability_agent"), ("A1_no_capability", "M1_name_category"), ("M5_capability_rules", "M5_capability_rules")):
            start = time.perf_counter(); selected, plan = _retrieve(method, task, registry); elapsed = time.perf_counter() - start
            selected_set = set(selected); tp = len(selected_set & expected)
            precision = tp / len(selected_set) if selected_set else (1.0 if not expected else 0.0)
            recall = tp / len(expected) if expected else (1.0 if not selected_set else 0.0)
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            incompatible = set(registry.models) - expected
            rows.append({"task_id": task["task_id"], "variant": variant, "expected": sorted(expected), "selected": selected, "plan": plan, "precision": precision, "recall": recall, "f1": f1, "exact_set_match": float(selected_set == expected), "top1_accuracy": float(selected[0] == task["expected_top1"] if selected else task["expected_top1"] is None), "incompatible_rejection_rate": len(incompatible - selected_set) / len(incompatible) if incompatible else 1.0, "planning_seconds": elapsed, "tool_calls": len(plan)})
    summary = []
    for variant in ("A0_full", "A1_no_capability", "M5_capability_rules"):
        subset = [row for row in rows if row["variant"] == variant]
        summary.append({"variant": variant, "tasks": len(subset), **{field: float(np.mean([row[field] for row in subset])) for field in ("precision", "recall", "f1", "exact_set_match", "top1_accuracy", "incompatible_rejection_rate", "planning_seconds", "tool_calls")}})
    return rows, summary


def operator_benchmark(registry: Registry, client=None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = load_yaml("phase4_operators.yaml")["tasks"]
    rows = []
    for task in tasks:
        for variant in ("A0_full", "A8_rules", "A9_planning_only"):
            start = time.perf_counter()
            if variant == "A8_rules":
                plan = dependency_closure(task["rule_operator"], registry)
                if task["state"].get("requires_verification") and "op.output_validation" not in plan:
                    plan.append("op.output_validation")
            else:
                plan = _agent_operator(task, registry)
            planning_seconds = time.perf_counter() - start
            expected = task["expected"]
            harness = ToolHarness(); executed = []; failures = []; execution_seconds = 0.0
            if variant != "A9_planning_only":
                for operator in plan:
                    start = time.perf_counter()
                    try:
                        harness.execute(operator); executed.append(operator)
                    except Exception as exc:
                        failures.append(f"{operator}: {type(exc).__name__}: {exc}")
                    execution_seconds += time.perf_counter() - start
            rows.append({"task_id": task["task_id"], "variant": variant, "plan": plan, "expected": expected, "plan_correct": set(plan) == set(expected), "dependency_complete": all(dep in plan for item in plan for dep in registry.operator(item)["dependencies"]), "planned_tool_calls": len(plan), "executed_tool_calls": len(executed), "execution_success": bool(executed) and not failures if variant != "A9_planning_only" else False, "downstream_available": variant != "A9_planning_only" and bool(executed) and not failures, "failures": failures, "planning_seconds": planning_seconds, "operator_execution_seconds": execution_seconds})
    llm = OptionalLLMPlanner(client)
    status = llm.status()
    literal = []
    if client is not None:
        for task in tasks:
            item = literal_operator_selection(task, registry, client)
            harness = ToolHarness(); executed = []; failures = []; execution_seconds = 0.0
            for operator in item["plan"]:
                start = time.perf_counter()
                try:
                    harness.execute(operator); executed.append(operator)
                except Exception as exc:
                    failures.append(f"{operator}: {type(exc).__name__}: {exc}")
                execution_seconds += time.perf_counter() - start
            item.update({"executed_tool_calls": len(executed), "execution_success": bool(executed) and not failures, "downstream_available": bool(executed) and not failures, "failures": failures, "operator_execution_seconds": execution_seconds})
            literal.append(item)
    return rows, {"status": status, "literal_comparison": literal, "summary": literal_summary(literal), "proxy": "A8_rules is deterministic-to-rule, not literal LLM-to-rule"}
