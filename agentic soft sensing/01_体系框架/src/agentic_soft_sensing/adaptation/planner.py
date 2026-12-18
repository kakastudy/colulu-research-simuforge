from collections import defaultdict
from typing import Any

import numpy as np


ACTIONS = ["median", "knn", "mice", "subset", "label_history"]


def state_features(mask: np.ndarray, groups: list[str], critical_groups: list[str]) -> dict[str, np.ndarray]:
    index = {group: i for i, group in enumerate(groups)}
    critical_indices = [index[group] for group in critical_groups]
    missing = mask.mean(axis=1)
    critical = mask[:, critical_indices].mean(axis=1) if critical_indices else np.zeros(len(mask))
    critical_count = mask[:, critical_indices].sum(axis=1) if critical_indices else np.zeros(len(mask), dtype=int)
    bucket = np.where(missing == 0, "none", np.where(missing <= 0.20 + 1e-12, "low", np.where(missing <= 0.40 + 1e-12, "medium", "high")))
    critical_bucket = np.where(critical_count == 0, "0", np.where(critical_count == 1, "1", "2plus"))
    state = np.array([f"{b}:{c}" for b, c in zip(bucket, critical_bucket)], dtype=object)
    return {"missing_fraction": missing, "critical_fraction": critical, "critical_count": critical_count, "bucket": bucket, "critical_bucket": critical_bucket, "state": state}


def rule_actions(missing_fraction: np.ndarray, cfg: dict[str, Any]) -> np.ndarray:
    return np.where(missing_fraction <= cfg["rule_thresholds"]["median_max"] + 1e-12, "median", np.where(missing_fraction <= cfg["rule_thresholds"]["knn_max"] + 1e-12, "knn", "mice"))


def select_predictions(predictions: dict[str, np.ndarray], actions: np.ndarray) -> np.ndarray:
    output = np.empty(len(actions), dtype=float)
    for action in ACTIONS:
        take = actions == action
        if take.any():
            output[take] = predictions[action][take]
    if not np.isfinite(output).all():
        raise RuntimeError("Planner selected a nonfinite prediction")
    return output


def risk_scores(predictions: dict[str, np.ndarray], state: dict[str, np.ndarray], clean_rmse: float, cfg: dict[str, Any]) -> np.ndarray:
    stack = np.stack([predictions[action] for action in ACTIONS], axis=1)
    disagreement = np.std(stack, axis=1)
    scale = max(clean_rmse * 2, 1e-9)
    disagreement = np.minimum(1.0, disagreement / scale)
    weights = cfg["risk_weights"]
    score = weights["missing_fraction"] * state["missing_fraction"] + weights["critical_fraction"] * state["critical_fraction"] + weights["disagreement"] * disagreement
    score = np.where(state["missing_fraction"] == 0, 0.0, score)
    return np.clip(score, 0.0, 1.0)


def calibrate_policy(validation: list[dict[str, Any]], groups: list[str], critical_groups: list[str], clean_rmse: float, cfg: dict[str, Any]) -> dict[str, Any]:
    sums = defaultdict(lambda: defaultdict(float))
    counts = defaultdict(lambda: defaultdict(int))
    bucket_sums = defaultdict(lambda: defaultdict(float))
    bucket_counts = defaultdict(lambda: defaultdict(int))
    global_sums = defaultdict(float)
    global_counts = defaultdict(int)
    risk_values = []
    for record in validation:
        state = state_features(record["mask"], groups, critical_groups)
        risk = risk_scores(record["predictions"], state, clean_rmse, cfg)
        risk_values.append(risk)
        y = record["y"]
        for i, key in enumerate(state["state"]):
            bucket = str(state["bucket"][i])
            for action in ACTIONS:
                error = float((y[i] - record["predictions"][action][i]) ** 2)
                sums[key][action] += error
                counts[key][action] += 1
                bucket_sums[bucket][action] += error
                bucket_counts[bucket][action] += 1
                global_sums[action] += error
                global_counts[action] += 1
    def choose(s, c):
        candidates = [action for action in ACTIONS if c.get(action, 0) >= cfg["minimum_state_rows"]]
        if not candidates:
            return None
        best = min(s[action] / c[action] for action in candidates)
        for action in cfg["action_priority"]:
            if action in candidates and s[action] / c[action] <= best + 1e-12:
                return action
        return min(candidates, key=lambda action: s[action] / c[action])
    global_action = choose(global_sums, global_counts) or "median"
    bucket_policy = {}
    for bucket in sorted(bucket_sums):
        bucket_policy[bucket] = choose(bucket_sums[bucket], bucket_counts[bucket]) or global_action
    state_policy = {}
    state_details = {}
    for key in sorted(sums):
        action = choose(sums[key], counts[key])
        bucket = key.split(":", 1)[0]
        state_policy[key] = action or bucket_policy.get(bucket, global_action)
        state_details[key] = {"rows": int(counts[key][ACTIONS[0]]), "selected": state_policy[key], "rmse": {a: float(np.sqrt(sums[key][a] / counts[key][a])) for a in ACTIONS}}
    risk_values = np.concatenate(risk_values)
    thresholds = {str(level): float(np.quantile(risk_values, level, method="higher")) if level < 1 else float("inf") for level in cfg["risk_coverage_levels"]}
    fixed_threshold = float(np.quantile(risk_values, cfg["rejection_target_coverage"], method="higher"))
    return {"method": "validation_calibrated_deterministic_capability_planner", "global_action": global_action, "bucket_policy": bucket_policy, "state_policy": state_policy, "state_details": state_details, "risk_thresholds": thresholds, "rejection_threshold": fixed_threshold, "rejection_target_coverage": cfg["rejection_target_coverage"], "risk_score_quantiles": {str(q): float(np.quantile(risk_values, q)) for q in (0, .5, .8, .9, .95, .99, 1)}, "clean_validation_rmse": clean_rmse, "validation_rows": int(len(risk_values))}


def adaptive_actions(mask: np.ndarray, groups: list[str], critical_groups: list[str], policy: dict[str, Any]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    state = state_features(mask, groups, critical_groups)
    actions = np.array([policy["state_policy"].get(str(key), policy["bucket_policy"].get(str(key).split(":", 1)[0], policy["global_action"])) for key in state["state"]], dtype=object)
    return actions, state


def oracle_action(predictions: dict[str, np.ndarray], y: np.ndarray) -> str:
    return min(ACTIONS, key=lambda action: float(np.mean((y - predictions[action]) ** 2)))
