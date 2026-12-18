from typing import Any

import numpy as np
import pandas as pd

from ..transfer.strategies import fit_fine_tune, fit_scratch, predict_strategy, rule_selection


TRANSFER_ORDER = ("T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral", "T0_from_scratch")


def _rmse(y: np.ndarray, prediction: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(prediction)) ** 2)))


def conservative_transfer(context, X: pd.DataFrame, y: np.ndarray, budget_n: int, cfg: dict[str, Any], manifest: dict[str, Any], tools: list[str], margin: float = .10, blocks: int = 3, min_block_wins: int = 3, minimum_labels: int | None = 50) -> tuple[str, list[str], dict[str, Any]]:
    """Select an adaptation only if it beats direct transfer by a margin and across chronological blocks."""
    plan = ["direct_transfer_is_mandatory_baseline", "chronological_internal_holdout", f"minimum_improvement={margin:.3f}", f"minimum_block_wins={min_block_wins}/{blocks}", f"minimum_target_labels={max(int(cfg['min_internal_selection_labels']), int(minimum_labels or 0))}"]
    if budget_n < max(int(cfg["min_internal_selection_labels"]), int(minimum_labels or 0)):
        plan.append("insufficient_labels_keep_direct")
        return "T1_direct", plan, {"direct_fallback": True, "scores": {}, "block_wins": {}}
    split = int(len(y) * cfg["internal_train_fraction"])
    if split < 3 or len(y) - split < max(blocks, 2):
        plan.append("insufficient_internal_holdout_keep_direct")
        return "T1_direct", plan, {"direct_fallback": True, "scores": {}, "block_wins": {}}
    train_X, val_X = X.iloc[:split], X.iloc[split:]
    train_y, val_y = y[:split], y[split:]
    parameter_supported = manifest.get("model_type") == "linear_regression" and manifest.get("transfer_capability") in ("parameter_residual", "parameter_residual_ridge", "residual_ridge") and "op.parameter_residual_ridge" in tools
    fitted = {"T0_from_scratch": fit_scratch(context, train_X, train_y, cfg["scratch_ridge_alpha"])}
    if parameter_supported:
        fitted["T2_fine_tune"] = fit_fine_tune(context, train_X, train_y, cfg["residual_ridge_alpha"])
    candidates = ["T1_direct", "T3_feature_alignment", "T4_coral", "T0_from_scratch"]
    if parameter_supported:
        candidates.append("T2_fine_tune")
    predictions = {strategy: predict_strategy(strategy, context, val_X, fitted) for strategy in candidates}
    scores = {strategy: _rmse(val_y, values) for strategy, values in predictions.items()}
    direct = scores["T1_direct"]
    block_wins = {}
    for strategy in candidates:
        if strategy == "T1_direct":
            continue
        wins = 0
        for indices in np.array_split(np.arange(len(val_y)), min(blocks, len(val_y))):
            if len(indices) == 0:
                continue
            if _rmse(val_y[indices], predictions[strategy][indices]) < _rmse(val_y[indices], predictions["T1_direct"][indices]):
                wins += 1
        block_wins[strategy] = wins
    eligible = [strategy for strategy in candidates if strategy != "T1_direct" and scores[strategy] <= direct * (1 - margin) and block_wins.get(strategy, 0) >= min_block_wins]
    if not eligible:
        plan.append("no_candidate_passed_margin_and_block_stability_keep_direct")
        return "T1_direct", plan, {"direct_fallback": True, "scores": scores, "block_wins": block_wins}
    selected = min(eligible, key=lambda strategy: (scores[strategy], TRANSFER_ORDER.index(strategy)))
    plan.append(f"selected={selected}")
    return selected, plan, {"direct_fallback": False, "scores": scores, "block_wins": block_wins}


def select_transfer_from_evidence(evidence: dict[str, Any], budget_n: int, margin: float, min_block_wins: int, minimum_labels: int) -> str:
    scores = evidence.get("scores", {}); wins = evidence.get("block_wins", {})
    if budget_n < minimum_labels or "T1_direct" not in scores:
        return "T1_direct"
    direct = scores["T1_direct"]
    eligible = [strategy for strategy in scores if strategy != "T1_direct" and scores[strategy] <= direct * (1 - margin) and wins.get(strategy, 0) >= min_block_wins]
    return min(eligible, key=lambda strategy: (scores[strategy], TRANSFER_ORDER.index(strategy))) if eligible else "T1_direct"


def conservative_missing_policy(policy: dict[str, Any], records: list[dict[str, Any]], groups: list[str], critical: list[str], margin: float = .10, minimum_rows: int = 100) -> dict[str, Any]:
    """Prefer KNN unless validation evidence strongly supports another action in a state."""
    from ..adaptation.planner import state_features

    sums: dict[str, dict[str, float]] = {}
    counts: dict[str, int] = {}
    for record in records:
        states = state_features(record["mask"], groups, critical)["state"]
        for i, key in enumerate(states):
            key = str(key)
            counts[key] = counts.get(key, 0) + 1
            bucket = sums.setdefault(key, {})
            for action in ("median", "knn", "label_history"):
                if action in record["predictions"]:
                    bucket[action] = bucket.get(action, 0.0) + float((record["y"][i] - record["predictions"][action][i]) ** 2)
    states = {}
    evidence = {}
    for key, count in counts.items():
        if count < minimum_rows or "knn" not in sums[key]:
            states[key] = "knn"
            evidence[key] = {"rows": count, "selected": "knn", "reason": "insufficient_state_evidence"}
            continue
        rmse = {action: float(np.sqrt(value / count)) for action, value in sums[key].items()}
        baseline = rmse["knn"]
        eligible = [action for action in ("median", "label_history") if action in rmse and rmse[action] <= baseline * (1 - margin)]
        selected = min(eligible, key=lambda action: rmse[action]) if eligible else "knn"
        states[key] = selected
        evidence[key] = {"rows": count, "selected": selected, "rmse": rmse, "reason": "validation_margin" if selected != "knn" else "knn_fallback"}
    return {**policy, "global": "knn", "buckets": {key: "knn" for key in policy.get("buckets", {})}, "states": states, "conservative_evidence": evidence, "policy": "knn_fallback_validation_margin"}


def conservative_e3_policy(policy: dict[str, Any], margin: float = .10, minimum_rows: int = 100) -> dict[str, Any]:
    """Conservative five-action E3 policy: KNN fallback unless a state clears a validation margin."""
    states = {}; details = {}
    priority = ("median", "mice", "subset", "label_history")
    for key, detail in policy.get("state_details", {}).items():
        rows = int(detail.get("rows", 0)); scores = detail.get("rmse", {})
        if rows < minimum_rows or "knn" not in scores:
            selected = "knn"; reason = "insufficient_state_evidence"
        else:
            baseline = scores["knn"]
            eligible = [action for action in priority if action in scores and scores[action] <= baseline * (1 - margin)]
            selected = min(eligible, key=lambda action: (scores[action], priority.index(action))) if eligible else "knn"
            reason = "validation_margin" if selected != "knn" else "knn_fallback"
        states[key] = selected
        details[key] = {**detail, "conservative_selected": selected, "conservative_reason": reason}
    return {**policy, "method": "v2_knn_fallback_validation_margin", "global_action": "knn", "bucket_policy": {key: "knn" for key in policy.get("bucket_policy", {})}, "state_policy": states, "state_details": details, "minimum_state_rows": minimum_rows, "minimum_improvement": margin}


def strong_rule_transfer(budget_n: int, shift: dict[str, float], threshold: float) -> tuple[str, list[str]]:
    return rule_selection(budget_n, shift, threshold), ["fixed_budget_shift_rule"]
