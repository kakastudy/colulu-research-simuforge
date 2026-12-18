import time
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import load_yaml
from ..contracts import TaskSpec
from ..provenance import write_json
from ..registry import Registry, feature_set_features


METHODS = ["M1_name_category", "M2_input_names", "M3_semantic_unit_domain", "M4_capability_agent", "M5_capability_rules"]


def _available(spec: dict[str, Any]) -> list[str]:
    value = spec["available"]
    if value == "full":
        return feature_set_features("mendeley_v1")
    if isinstance(value, str) and value.startswith("full_minus_"):
        missing = value.removeprefix("full_minus_")
        return [name for name in feature_set_features("mendeley_v1") if name != missing]
    return list(value)


def _task(spec: dict[str, Any]) -> TaskSpec:
    return TaskSpec(task_id=spec["task_id"], dataset_id="mendeley_blast_furnace", target=spec["target"], target_unit=spec["target_unit"], horizon_minutes=spec["horizon_minutes"], feature_set_id=spec["feature_set_id"], available_features=tuple(_available(spec)), feature_units={"last_si": spec["target_unit"], "si_mean_3": spec["target_unit"]})


def _rank(ids: list[str], registry: Registry, preferred: str | None) -> list[str]:
    return sorted(ids, key=lambda model_id: (0 if preferred and registry.model(model_id)["model_type"] == preferred else 1, model_id))


def _retrieve(method: str, spec: dict[str, Any], registry: Registry) -> tuple[list[str], list[str]]:
    task = _task(spec)
    preferred = spec.get("preferred_type")
    ids = list(registry.models)
    plan: list[str] = []
    if method == "M1_name_category":
        selected = [model_id for model_id in ids if not preferred or registry.model(model_id)["model_type"] == preferred]
        return _rank(selected, registry, preferred), ["name_or_category_match"]
    if method == "M2_input_names":
        available = set(task.available_features)
        selected = [model_id for model_id in ids if set(registry.model(model_id)["input_schema"]["required_features"]).issubset(available)]
        return _rank(selected, registry, preferred), ["input_name_match"]
    if method == "M3_semantic_unit_domain":
        selected = []
        for model_id in ids:
            manifest = registry.model(model_id)
            if manifest["target"] == task.target and manifest["target_unit"] == task.target_unit and task.horizon_minutes in manifest["supported_horizons_minutes"] and manifest["feature_set"] in ("any", task.feature_set_id):
                if set(manifest["input_schema"]["required_features"]).issubset(task.available_features):
                    selected.append(model_id)
        return _rank(selected, registry, preferred), ["semantic_target", "unit", "domain", "input_names"]
    if method == "M4_capability_agent":
        plan = ["parse_task", "check_schema", "check_semantics_and_units", "check_capability_constraints", "rank_candidates"]
        selected = []
        for model_id in ids:
            check = registry.check(model_id, task)
            if not check.compatible:
                continue
            if spec.get("requires_uncertainty") and registry.model(model_id)["uncertainty_capability"] == "point_only":
                continue
            selected.append(model_id)
        return _rank(selected, registry, preferred), plan
    if method == "M5_capability_rules":
        plan = ["full_profile_rule_filter"]
        selected = []
        for model_id in ids:
            if not registry.check(model_id, task).compatible:
                continue
            if spec.get("requires_uncertainty") and registry.model(model_id)["uncertainty_capability"] == "point_only":
                continue
            selected.append(model_id)
        return _rank(selected, registry, preferred), plan
    raise ValueError(method)


def run_e1(output_dir: Path) -> dict[str, Any]:
    registry = Registry()
    tasks = load_yaml("e1_tasks.yaml")["tasks"]
    rows = []
    for spec in tasks:
        expected = set(spec["expected_models"])
        for method in METHODS:
            start = time.perf_counter()
            selected, plan = _retrieve(method, spec, registry)
            elapsed = time.perf_counter() - start
            selected_set = set(selected)
            tp = len(selected_set & expected)
            precision = tp / len(selected_set) if selected_set else (1.0 if not expected else 0.0)
            recall = tp / len(expected) if expected else (1.0 if not selected_set else 0.0)
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            incompatible = set(registry.models) - expected
            rejection = len(incompatible - selected_set) / len(incompatible) if incompatible else 1.0
            top1 = selected[0] if selected else None
            rows.append({"task_id": spec["task_id"], "method": method, "expected": sorted(expected), "selected": selected, "precision": precision, "recall": recall, "f1": f1, "incompatible_rejection_rate": rejection, "top1_accuracy": float(top1 == spec["expected_top1"]), "exact_set_match": float(selected_set == expected), "elapsed_seconds": elapsed, "tool_calls": len(plan), "plan": plan})
    summary = []
    for method in METHODS:
        subset = [row for row in rows if row["method"] == method]
        summary.append({"method": method, "tasks": len(subset), "precision": sum(r["precision"] for r in subset) / len(subset), "recall": sum(r["recall"] for r in subset) / len(subset), "f1": sum(r["f1"] for r in subset) / len(subset), "incompatible_rejection_rate": sum(r["incompatible_rejection_rate"] for r in subset) / len(subset), "top1_accuracy": sum(r["top1_accuracy"] for r in subset) / len(subset), "exact_set_match": sum(r["exact_set_match"] for r in subset) / len(subset), "mean_elapsed_seconds": sum(r["elapsed_seconds"] for r in subset) / len(subset), "mean_tool_calls": sum(r["tool_calls"] for r in subset) / len(subset)})
    result = {"benchmark": "independent_manual_task_model_compatibility_v1", "tasks": tasks, "rows": rows, "summary": summary, "note": "M4 is a deterministic capability-planning module, not an LLM. No Agent gain is claimed from equal M4/M5 retrieval correctness."}
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "e1_results.json", result)
    pd.DataFrame(summary).to_csv(output_dir / "e1_summary.csv", index=False)
    return result
