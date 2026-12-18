import time
from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import KNNImputer
from sklearn.preprocessing import StandardScaler

from ..adaptation.missingness import Scenario, apply_mask, generate_mask, mask_digest, process_groups
from ..adaptation.planner import state_features
from ..adaptation.strategies import LABEL_HISTORY, fit_ridge, predict
from ..config import load_yaml
from ..evaluation.metrics import metrics
from .statistics import block_errors


ACTIONS = ["median", "knn", "label_history"]
VARIANTS = ["A0_full", "A2_no_feature_knowledge", "A4_no_adaptation_agent", "A8_rules"]


class E6Imputers:
    def __init__(self, train: pd.DataFrame, feature_names: list[str], cfg: dict[str, Any]):
        self.feature_names = feature_names
        self.scaler = StandardScaler().fit(train[feature_names])
        indices = np.linspace(0, len(train) - 1, min(len(train), cfg["knn_reference_rows"]), dtype=int)
        reference = self.scaler.transform(train.iloc[indices][feature_names])
        self.estimator = KNNImputer(n_neighbors=cfg["knn_neighbors"], weights="distance").fit(reference)

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        if not X[self.feature_names].isna().to_numpy().any():
            return X[self.feature_names].copy()
        scaled = self.scaler.transform(X[self.feature_names])
        filled = self.estimator.transform(scaled)
        raw = self.scaler.inverse_transform(filled)
        output = pd.DataFrame(raw, columns=self.feature_names, index=X.index)
        observed = X[self.feature_names].notna().to_numpy()
        return output.where(~observed, X[self.feature_names].to_numpy())


def scenario_grid(cfg: dict[str, Any]) -> list[Scenario]:
    result = []
    for mechanism in cfg["missing_mechanisms"]:
        for ratio in cfg["missing_ratios"]:
            for seed in cfg["seeds"]:
                if mechanism == "continuous":
                    result.append(Scenario(mechanism, ratio, seed, window_hours=cfg["continuous_window_hours"]))
                elif mechanism == "structural":
                    result.append(Scenario(mechanism, ratio, seed, variant=cfg["structural_variant"]))
                elif mechanism == "importance":
                    result.append(Scenario(mechanism, ratio, seed, tier=cfg["importance_tier"]))
                elif mechanism == "joint":
                    result.append(Scenario(mechanism, ratio, seed, window_hours=cfg["continuous_window_hours"]))
                elif mechanism == "mcar":
                    result.append(Scenario(mechanism, ratio, seed))
                else:
                    raise ValueError(f"Unsupported E6 missing mechanism: {mechanism}")
    return result


def _choose(sums, counts, priority, minimum):
    candidates = [action for action in ACTIONS if counts.get(action, 0) >= minimum]
    if not candidates:
        return None
    best = min(sums[action] / counts[action] for action in candidates)
    return next((action for action in priority if action in candidates and sums[action] / counts[action] <= best + 1e-12), min(candidates, key=lambda action: sums[action] / counts[action]))


def calibrate_missing(records: list[dict[str, Any]], groups: list[str], critical: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    global_sums = defaultdict(float); global_counts = defaultdict(int)
    bucket_sums = defaultdict(lambda: defaultdict(float)); bucket_counts = defaultdict(lambda: defaultdict(int))
    state_sums = defaultdict(lambda: defaultdict(float)); state_counts = defaultdict(lambda: defaultdict(int))
    for record in records:
        state = state_features(record["mask"], groups, critical)
        for i, key in enumerate(state["state"]):
            bucket = str(state["bucket"][i])
            for action in ACTIONS:
                error = float((record["y"][i] - record["predictions"][action][i]) ** 2)
                global_sums[action] += error; global_counts[action] += 1
                bucket_sums[bucket][action] += error; bucket_counts[bucket][action] += 1
                state_sums[str(key)][action] += error; state_counts[str(key)][action] += 1
    global_action = _choose(global_sums, global_counts, cfg["action_priority"], cfg["minimum_state_rows"]) or cfg["action_priority"][0]
    buckets = {bucket: _choose(sums, bucket_counts[bucket], cfg["action_priority"], cfg["minimum_state_rows"]) or global_action for bucket, sums in bucket_sums.items()}
    states = {key: _choose(sums, state_counts[key], cfg["action_priority"], cfg["minimum_state_rows"]) or buckets.get(key.split(":", 1)[0], global_action) for key, sums in state_sums.items()}
    return {"global": global_action, "buckets": buckets, "states": states, "critical_groups": list(critical), "state_counts": {key: int(counts[ACTIONS[0]]) for key, counts in state_counts.items()}, "validation_rows": int(global_counts[ACTIONS[0]])}


def select_actions(policy: dict[str, Any], mask: np.ndarray, groups: list[str]) -> np.ndarray:
    state = state_features(mask, groups, policy["critical_groups"])
    return np.array([policy["states"].get(str(key), policy["buckets"].get(str(key).split(":", 1)[0], policy["global"])) for key in state["state"]], dtype=object)


def _selected(predictions: dict[str, np.ndarray], actions: np.ndarray) -> np.ndarray:
    output = np.empty(len(actions), dtype=float)
    for action in ACTIONS:
        take = actions == action
        if take.any():
            output[take] = predictions[action][take]
    if not np.isfinite(output).all():
        raise ValueError("E6 missing action selected a nonfinite prediction")
    return output


def run_missing(fold: dict[str, Any], feature_names: list[str], importance: dict[str, Any], cfg: dict[str, Any], lag: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    train, validation, test = fold["train"], fold["validation"], fold["test"]
    groups = process_groups(feature_names); critical = importance["order"][:cfg["critical_group_count"]]
    phase3 = load_yaml("phase3.yaml")["phase3"]
    start = time.perf_counter(); base = fit_ridge(train[feature_names], train.target.to_numpy(), 1.0); history = fit_ridge(train[LABEL_HISTORY], train.target.to_numpy(), 1.0); imputers = E6Imputers(train, feature_names, cfg); setup_seconds = time.perf_counter() - start
    records = []; validation_records = []; rows = []; blocks = []; efficiency = []
    for scenario in scenario_grid(cfg):
        val_mask = generate_mask(validation.target_time, groups, scenario, phase3, importance["order"], 1)
        test_mask = generate_mask(test.target_time, groups, scenario, phase3, importance["order"], 2)
        val_X = apply_mask(validation, feature_names, groups, val_mask); test_X = apply_mask(test, feature_names, groups, test_mask)
        start = time.perf_counter(); val_knn = imputers.transform(val_X); val_impute_seconds = time.perf_counter() - start
        start = time.perf_counter(); test_knn = imputers.transform(test_X); test_impute_seconds = time.perf_counter() - start
        val_predictions = {"median": predict(base, val_X), "knn": predict(base, val_knn), "label_history": predict(history, val_X[LABEL_HISTORY])}
        test_predictions = {}; prediction_seconds = {}
        for action, model, X in (("median", base, test_X), ("knn", base, test_knn), ("label_history", history, test_X[LABEL_HISTORY])):
            start = time.perf_counter(); test_predictions[action] = predict(model, X); prediction_seconds[action] = time.perf_counter() - start
        record = {"scenario": scenario, "mask": val_mask, "test_mask": test_mask, "y": validation.target.to_numpy(), "predictions": val_predictions, "test_predictions": test_predictions, "impute_seconds": val_impute_seconds + test_impute_seconds, "test_imputation_seconds": test_impute_seconds, "prediction_seconds_by_action": prediction_seconds, "mask_sha256": mask_digest(test_mask)}
        records.append(record); validation_records.append(record)
    start = time.perf_counter(); policy = calibrate_missing(validation_records, groups, critical, cfg); no_knowledge = calibrate_missing(validation_records, groups, [], cfg); calibration_seconds = time.perf_counter() - start
    for record in records:
        scenario = record["scenario"]; mask = record["test_mask"]; preds = record["test_predictions"]
        planning = {}
        start = time.perf_counter(); actions = select_actions(policy, mask, groups); planning["A0_full"] = time.perf_counter() - start
        start = time.perf_counter(); no_knowledge_actions = select_actions(no_knowledge, mask, groups); planning["A2_no_feature_knowledge"] = time.perf_counter() - start
        start = time.perf_counter(); fixed = np.full(len(test), "median", dtype=object); planning["A4_no_adaptation_agent"] = time.perf_counter() - start
        start = time.perf_counter(); rule = np.where(mask.mean(axis=1) <= cfg["rule_missing_threshold"] + 1e-12, "median", "knn"); planning["A8_rules"] = time.perf_counter() - start
        variant_actions = {"A0_full": actions, "A2_no_feature_knowledge": no_knowledge_actions, "A4_no_adaptation_agent": fixed, "A8_rules": rule}
        outputs = {variant: _selected(preds, selected) for variant, selected in variant_actions.items()}
        outputs.update({"M1_median": preds["median"], "M2_knn": preds["knn"], "M3_label_history": preds["label_history"]})
        for variant, output in outputs.items():
            selected = variant_actions.get(variant)
            action_counts = {action: int((selected == action).sum()) for action in ACTIONS} if selected is not None else {}
            fixed_action = {"M1_median": "median", "M2_knn": "knn", "M3_label_history": "label_history"}.get(variant)
            if fixed_action:
                action_counts = {fixed_action: len(test)}
            operator_seconds = sum(record["prediction_seconds_by_action"][action] for action, count in action_counts.items() if count)
            if action_counts.get("knn", 0):
                operator_seconds += record["test_imputation_seconds"]
            row = {"release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "mechanism": scenario.mechanism, "ratio": scenario.ratio, "seed": scenario.seed, "variant": variant, "available": True, **metrics(test.target.to_numpy(), output), "unsafe_rate": float((np.abs(test.target.to_numpy() - output) > .25).mean()), "mask_sha256": record["mask_sha256"], "action_counts": action_counts, "planning_seconds": planning.get(variant, 0.0), "operator_seconds": operator_seconds, "test_imputation_seconds": record["test_imputation_seconds"] if action_counts.get("knn", 0) else 0.0, "tool_calls": sum(count > 0 for count in action_counts.values())}
            rows.append(row)
        for item in block_errors(test.target_time, test.target.to_numpy(), outputs, cfg["block_days"]):
            blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "mechanism": scenario.mechanism, "ratio": scenario.ratio, "seed": scenario.seed, **item})
        efficiency.append({"component": "missingness", "release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "setup_seconds": setup_seconds, "calibration_seconds": calibration_seconds, "imputation_seconds": record["impute_seconds"], "planning_seconds": planning["A0_full"], "planning_seconds_by_variant": planning, "test_imputation_seconds": record["test_imputation_seconds"], "prediction_seconds_by_action": record["prediction_seconds_by_action"], "tool_calls": 3})
    return rows, blocks, efficiency, {"A0_full": policy, "A2_no_feature_knowledge": no_knowledge}
