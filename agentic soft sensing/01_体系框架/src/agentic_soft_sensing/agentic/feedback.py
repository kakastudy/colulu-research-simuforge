from collections import defaultdict
from typing import Any


def _rate(rows: list[dict[str, Any]], field: str) -> float | None:
    values = [row[field] for row in rows if row.get(field) is not None]
    return sum(values) / len(values) if values else None


def optimize_from_development(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups = defaultdict(list)
    for row in rows:
        if row.get("split") == "development":
            groups[row["variant"]].append(row)
    full = groups.get("A0_full", [])
    gate = groups.get("A5_no_gate", [])
    rollback = groups.get("A7_no_rollback", [])
    direct = groups.get("A3_no_transfer_agent", [])
    rules = groups.get("A8_rules", [])
    full_success = _rate(full, "task_success")
    direct_success = _rate(direct, "task_success")
    full_unsafe = _rate(full, "unsafe_action")
    gate_unsafe = _rate(gate, "unsafe_action")
    full_rollbacks = sum(row.get("action") == "rollback" for row in full)
    suppressed = sum(any(item.get("action") == "rollback_suppressed" for item in row.get("feedback", [])) for row in rollback)
    rules_success = _rate(rules, "task_success")
    llm_fallbacks = sum(row.get("planner_source") == "rules_fallback" for row in full)
    literal_evaluated = any(row.get("planner_source") in ("llm", "rules_fallback", "hybrid_consensus") for row in full)
    decisions = []
    gate_evidence = gate_unsafe is not None and full_unsafe is not None and gate_unsafe > full_unsafe
    rollback_evidence = suppressed > 0 and full_rollbacks > 0
    transfer = "conservative_validation" if direct_success is not None and full_success is not None and direct_success < full_success else "direct"
    median = groups.get("A4_no_adaptation_agent", [])
    median_success = _rate(median, "task_success")
    median_unsafe = _rate(median, "unsafe_action")
    adaptation = "risk_aware" if full_success is not None and median_success is not None and full_success >= median_success and (full_unsafe is None or median_unsafe is None or full_unsafe <= median_unsafe) else "knn"
    consensus = rules_success is not None and full_success is not None and (rules_success >= full_success or llm_fallbacks > 0)
    decisions.append({"module": "evaluation_gate", "selected": True, "evidence": {"A0_unsafe": full_unsafe, "A5_unsafe": gate_unsafe, "ablation_support": gate_evidence}, "rule": "mandatory independent gate; ablation gain is reported separately from safety policy"})
    decisions.append({"module": "rollback", "selected": True, "evidence": {"A0_rollbacks": full_rollbacks, "A7_suppressed": suppressed, "ablation_support": rollback_evidence}, "rule": "mandatory rollback; removal is evaluated only as a controlled ablation"})
    decisions.append({"module": "transfer", "selected": transfer, "evidence": {"A0_success": full_success, "A3_direct_success": direct_success}, "rule": "use conservative validation when fixed direct loses task success; direct remains mandatory fallback"})
    decisions.append({"module": "adaptation", "selected": adaptation, "evidence": {"A0_success": full_success, "A4_success": median_success, "A0_unsafe": full_unsafe, "A4_unsafe": median_unsafe}, "rule": "use risk-aware planning when not worse than fixed median; KNN is the conservative fallback"})
    decisions.append({"module": "llm_consensus", "selected": consensus, "evidence": {"A0_success": full_success, "A8_rules_success": rules_success, "A0_fallbacks": llm_fallbacks, "literal_evaluated": literal_evaluated}, "rule": "use strong-rule consensus when rules are not worse or literal planning falls back"})
    return {"development_only": True, "decisions": decisions, "optimized_policy": {"gate_required": True, "rollback_required": True, "transfer_policy": transfer, "adaptation_policy": adaptation, "hybrid_consensus": consensus, "gate_ablation_support": gate_evidence, "rollback_ablation_support": rollback_evidence, "literal_evaluated": literal_evaluated}, "holdout_not_used": True}


def transfer_grid_name(policy: dict[str, Any]) -> str:
    return f"Tgrid_m{int(round(policy['minimum_improvement'] * 100))}_w{int(policy['minimum_block_wins'])}_n{int(policy['minimum_target_labels'])}"


def missing_grid_name(policy: dict[str, Any]) -> str:
    return f"Mgrid_m{int(round(policy['minimum_improvement'] * 100))}_n{int(policy['minimum_state_rows'])}"


def _real_score(rows: list[dict[str, Any]], variant: str, baseline: str, folds: list[int], component: str) -> dict[str, Any]:
    keys = ("release_lag_minutes", "fold", "budget_fraction", "seed") if component == "transfer" else ("release_lag_minutes", "fold", "scenario_id", "seed")
    base = {tuple(row.get(key) for key in keys): row for row in rows if row["variant"] == baseline and row["fold"] in folds and row.get("rmse") is not None}
    selected = [row for row in rows if row["variant"] == variant and row["fold"] in folds and row.get("rmse") is not None and tuple(row.get(key) for key in keys) in base]
    if not selected:
        return {"n": 0, "mean_rmse": None, "mean_delta_vs_baseline": None, "negative_rate": None}
    deltas = [row["rmse"] - base[tuple(row.get(key) for key in keys)]["rmse"] for row in selected]
    return {"n": len(selected), "mean_rmse": sum(row["rmse"] for row in selected) / len(selected), "mean_delta_vs_baseline": sum(deltas) / len(deltas), "negative_rate": sum(delta > 1e-12 for delta in deltas) / len(deltas)}


def optimize_real_from_development(transfer_rows: list[dict[str, Any]], missing_rows: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    development = cfg["development_folds"]; holdout = cfg["holdout_folds"]
    def choose(rows, grid, baseline, component, name):
        candidates = []
        for policy in grid:
            variant = name(policy)
            score = _real_score(rows, variant, baseline, development, component)
            candidates.append({"variant": variant, "policy": policy, "development": score})
        valid = [item for item in candidates if item["development"]["n"]]
        if not valid:
            raise ValueError(f"No development evidence for {component} feedback")
        def rank(item):
            score = item["development"]; policy = item["policy"]
            return (score["negative_rate"], round(score["mean_rmse"], 12), -policy["minimum_improvement"], -policy.get("minimum_target_labels", policy.get("minimum_state_rows", 0)), -policy.get("minimum_block_wins", 0))
        selected = min(valid, key=rank)
        return {"selected_variant": selected["variant"], "selected_policy": selected["policy"], "development": selected["development"], "holdout": _real_score(rows, selected["variant"], baseline, holdout, component), "baseline": baseline, "candidates": candidates, "selection_rule": "development folds only: minimize negative rate, then mean RMSE, then stricter margin/rows/block wins"}
    transfer = choose(transfer_rows, cfg["transfer_grid"], "A3_direct", "transfer", transfer_grid_name)
    missing = choose(missing_rows, cfg["missing_grid"], "M2_knn", "missingness", missing_grid_name)
    return {"development_folds": development, "holdout_folds": holdout, "holdout_not_used_for_selection": True, "transfer": transfer, "missing": missing}
