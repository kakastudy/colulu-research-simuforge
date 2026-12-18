import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import PROJECT_ROOT, load_yaml
from ..provenance import sha256, write_json
from .contracts import DomainContract, Scenario
from .readiness import current_external_readiness
from .tools import synthetic_data
from .workflow import SystemWorkflow


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def _summary(rows: list[dict[str, Any]], keys: list[str]) -> list[dict[str, Any]]:
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[key] for key in keys)].append(row)
    output = []
    for key, items in sorted(groups.items()):
        row = dict(zip(keys, key)); row["n_runs"] = len(items)
        for field in ("task_success", "unsafe_action", "prediction_available"):
            row[field] = float(sum(item[field] for item in items) / len(items))
        row["gate_rejections"] = sum(any(role["role"] == "evaluation" and role["action"] == "reject" for role in item["roles"]) for item in items)
        row["rollbacks"] = sum(item["action"] == "rollback" for item in items)
        row["mean_tool_calls"] = float(sum(item["tool_call_count"] for item in items) / len(items))
        row["mean_elapsed_seconds"] = float(sum(item["elapsed_seconds"] for item in items) / len(items))
        finite = [item["final_rmse"] for item in items if item["final_rmse"] is not None]
        row["mean_final_rmse"] = float(sum(finite) / len(finite)) if finite else None
        output.append(row)
    return output


def run_p3(data_root: Path, output_dir: Path, trace=None) -> dict[str, Any]:
    started = time.perf_counter(); cfg = load_yaml("p3.yaml")["p3"]; output_dir.mkdir(parents=True, exist_ok=True)
    external = current_external_readiness(data_root, cfg["external_minimum_rows"], cfg["external_minimum_shared_features"])
    if trace:
        trace.event("p3_external_gate", "completed", gate_status=external["status"], blockers=external.get("blockers", []), cross_device_run=False, cross_process_run=False)
    rows = []; workflow = SystemWorkflow()
    for domain_cfg in cfg["domains"]:
        domain = DomainContract.from_config(domain_cfg)
        for scenario_cfg in cfg["scenarios"]:
            scenario = Scenario.from_config(scenario_cfg)
            for seed in cfg["seeds"]:
                data = synthetic_data(domain, domain_cfg, scenario, cfg["data"], cfg["policy"], seed)
                for mode in cfg["modes"]:
                    row = workflow.run(domain, scenario, data, cfg["policy"], mode)
                    row["seed"] = seed; rows.append(row)
                    if trace:
                        trace.event("p3_system_run", "completed", domain=domain.domain_id, scenario=scenario.scenario_id, seed=seed, mode=mode, action=row["action"], task_success=row["task_success"], unsafe_action=row["unsafe_action"], operator_calls=row["tool_calls"])
    summary = _summary(rows, ["mode"])
    scenario_summary = _summary(rows, ["domain", "scenario", "mode"])
    domain_summary = _summary(rows, ["domain", "mode"])
    knowledge = [row["knowledge"] | {"seed": row["seed"], "mode": row["mode"], "task_success": row["task_success"], "unsafe_action": row["unsafe_action"]} for row in rows]
    plan_path = PROJECT_ROOT.parent / "uploads" / "Agentic_Soft_Sensing_Research_Framework_and_Experiments.md"
    result = {"phase": "p3_system_integration_and_external_readiness", "config": cfg, "external_readiness": external, "synthetic_evidence_kind": cfg["synthetic_evidence_kind"], "original_plan": {"path": str(plan_path), "sha256": sha256(plan_path) if plan_path.exists() else None, "sections": ["1.1", "3.1", "3.2", "4.1", "4.5", "11.2", "12", "14"]}, "rows": rows, "summary": summary, "scenario_summary": scenario_summary, "domain_summary": domain_summary, "knowledge": knowledge, "elapsed_seconds": time.perf_counter() - started, "notes": ["P3-A is a synthetic system-contract benchmark, not external or real cross-process evidence.", "The fixed_rule mode is a deliberately weak safety ablation: drift to candidate, finite output to deploy, no independent admission or rollback.", "Coordinated mode uses six explicit responsibility modules, deterministic numerical tools, an independent admission gate and a stable-version rollback.", "External P3-B is not run when readiness is blocked; ZJU is audit-only and no data are merged.", "No literal LLM is configured or evaluated; this is not an LLM benefit claim."]}
    _csv(output_dir / "p3_system_detail.csv", rows); _csv(output_dir / "p3_system_summary.csv", summary); _csv(output_dir / "p3_scenario_summary.csv", scenario_summary); _csv(output_dir / "p3_domain_summary.csv", domain_summary); _csv(output_dir / "p3_external_checks.csv", external.get("checks", [])); _csv(output_dir / "p3_knowledge.csv", knowledge)
    write_json(output_dir / "p3_results.json", result)
    return result
