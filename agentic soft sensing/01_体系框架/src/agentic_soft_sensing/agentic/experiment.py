import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import PROJECT_ROOT, load_yaml
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from ..system.contracts import DomainContract, Scenario
from ..system.tools import synthetic_data
from .feedback import optimize_from_development
from .planner import LLMPlanner, RulePlanner
from .workflow import AgenticWorkflow


VARIANTS = ("A0_full", "A1_no_capability", "A2_no_feature_knowledge", "A3_no_transfer_agent", "A4_no_adaptation_agent", "A5_no_gate", "A6_no_uncertainty", "A7_no_rollback", "A8_rules", "A9_planning_only")


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def _summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups = defaultdict(list)
    for row in rows:
        groups[(row["split"], row["variant"])].append(row)
    summary = []
    for (split, variant), items in sorted(groups.items()):
        executable = [row for row in items if row.get("task_success") is not None]
        finite = [row["final_rmse"] for row in items if row.get("final_rmse") is not None]
        planning = [row["plan"]["elapsed_seconds"] for row in items if row.get("plan") and row["plan"].get("elapsed_seconds") is not None]
        summary.append({"split": split, "variant": variant, "runs": len(items), "executable_runs": len(executable), "task_success_rate": sum(row["task_success"] for row in executable) / len(executable) if executable else None, "unsafe_action_rate": sum(row["unsafe_action"] for row in executable) / len(executable) if executable else None, "prediction_available_rate": sum(row["prediction_available"] for row in items) / len(items), "gate_rejections": sum(any(role.get("role") == "evaluation" and role.get("action") == "reject" for role in row.get("roles", [])) for row in items), "rollbacks": sum(row.get("action") == "rollback" for row in items), "rollback_suppressed": sum(any(item.get("action") == "rollback_suppressed" for item in row.get("feedback", [])) for row in items), "mean_tool_calls": sum(row.get("tool_call_count", 0) for row in items) / len(items), "mean_elapsed_seconds": sum(row.get("elapsed_seconds", 0.0) for row in items) / len(items), "mean_planning_seconds": sum(planning) / len(planning) if planning else None, "mean_final_rmse": sum(finite) / len(finite) if finite else None, "llm_plans": sum(row.get("planner_source") == "llm" for row in items), "rule_fallbacks": sum(row.get("planner_source") == "rules_fallback" for row in items), "consensus_overrides": sum(row.get("planner_status") == "consensus_override" for row in items)})
    return summary


def run_synthetic_ablation(output_dir: Path, client=None, trace=None) -> dict[str, Any]:
    started = time.perf_counter(); cfg = load_yaml("agentic.yaml")["agentic"]; p3 = load_yaml("p3.yaml")["p3"]
    output_dir.mkdir(parents=True, exist_ok=True)
    literal = LLMPlanner(client) if client is not None else RulePlanner()
    rows = []
    for split, seeds in (("development", cfg["development_seeds"]), ("holdout", cfg["holdout_seeds"])):
        for domain_cfg in p3["domains"]:
            domain = DomainContract.from_config(domain_cfg)
            for scenario_cfg in p3["scenarios"]:
                scenario = Scenario.from_config(scenario_cfg)
                for seed in seeds:
                    data = synthetic_data(domain, domain_cfg, scenario, p3["data"], p3["policy"], seed)
                    for variant in VARIANTS:
                        workflow = AgenticWorkflow(literal, variant)
                        row = workflow.run(domain, scenario, data, p3["policy"])
                        row.update({"split": split, "seed": seed, "variant": variant})
                        rows.append(row)
                        if trace:
                            trace.event("agentic_synthetic", "completed", split=split, domain=domain.domain_id, scenario=scenario.scenario_id, seed=seed, variant=variant, action=row["action"], planner_source=row.get("planner_source"), planner_status=row.get("planner_status"), gate_reasons=row.get("gate_reasons", []), tool_calls=row.get("tool_call_count", 0))
    feedback = optimize_from_development(rows)
    holdout = []
    for domain_cfg in p3["domains"]:
        domain = DomainContract.from_config(domain_cfg)
        for scenario_cfg in p3["scenarios"]:
            scenario = Scenario.from_config(scenario_cfg)
            for seed in cfg["holdout_seeds"]:
                data = synthetic_data(domain, domain_cfg, scenario, p3["data"], p3["policy"], seed)
                row = AgenticWorkflow(literal, "A0_optimized", optimized_policy=feedback["optimized_policy"]).run(domain, scenario, data, p3["policy"])
                row.update({"split": "holdout", "seed": seed, "variant": "A0_optimized"})
                holdout.append(row)
                if trace:
                    trace.event("agentic_optimized", "completed", domain=domain.domain_id, scenario=scenario.scenario_id, seed=seed, action=row["action"], planner_source=row.get("planner_source"), planner_status=row.get("planner_status"))
    rows.extend(holdout)
    summary = _summary(rows)
    result = {"run_id": utc_now(), "phase": "agentic_v2_synthetic_ablation", "config": cfg, "variants": list(VARIANTS) + ["A0_optimized"], "rows": rows, "summary": summary, "feedback": feedback, "llm_calls": literal.calls if isinstance(literal, LLMPlanner) else [], "llm_enabled": client is not None, "privacy": {"industrial_data_sent": False, "synthetic_only_prompts": True, "expected_actions_sent": False, "hidden_failures_sent": False}, "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "elapsed_seconds": time.perf_counter() - started, "notes": ["A0 uses literal LLM only when --llm is provided; A8 is the strong deterministic rule baseline.", "A1-A7 are execution-time module ablations; A9 plans but executes no numerical tools.", "LLM prompts contain only allowlisted synthetic flags; hidden candidate bias, tool failures, expected actions and real observations are not sent.", "Development seeds select feedback policies; holdout seed is not used to select them.", "Synthetic task success is a contract/action metric, not real industrial performance or cross-device evidence."]}
    write_json(output_dir / "agentic_synthetic_results.json", result)
    _csv(output_dir / "agentic_synthetic_summary.csv", summary)
    _csv(output_dir / "agentic_synthetic_detail.csv", [{key: value for key, value in row.items() if key not in ("test_predictions", "stable_test_predictions", "test_versions")} for row in rows])
    return result
