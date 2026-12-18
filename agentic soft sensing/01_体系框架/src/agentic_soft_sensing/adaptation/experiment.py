import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..data.splits import chronological_split
from ..evaluation.metrics import metrics
from ..provenance import sha256, write_json
from .missingness import Scenario, apply_mask, generate_mask, mask_digest, mask_stats, process_groups, scenarios
from .planner import ACTIONS, adaptive_actions, calibrate_policy, oracle_action, risk_scores, rule_actions, select_predictions, state_features
from .strategies import GroupImputers, SubsetBank, fit_ridge, predict, training_importance


METHODS = ["M0_complete_oracle", "M0_strict", "M1_median", "M2_knn", "M3_mice", "M4_fixed_subset", "M5_specialist", "M6_rules", "M7_agentic"]
ACTION_METHOD = {"median": "M1_median", "knn": "M2_knn", "mice": "M3_mice", "subset": "subset", "label_history": "label_history"}


def _split_code(split: str) -> int:
    return {"train": 0, "validation": 1, "test": 2}[split]


def _base_predictions(model, frame, feature_names) -> np.ndarray:
    return predict(model, frame[feature_names])


def _method_metrics(y: np.ndarray, pred: np.ndarray, accepted: np.ndarray, q: np.ndarray | float, cfg: dict[str, Any]) -> dict[str, Any]:
    finite = np.isfinite(pred)
    n = len(y)
    if np.any(~finite & accepted):
        raise RuntimeError("Accepted nonfinite prediction")
    accepted = accepted & finite
    error = np.abs(y - pred)
    all_metrics = metrics(y, pred) if finite.all() else {"n": n, "rmse": None, "mae": None, "r2": None, "bias": None}
    if accepted.any():
        accepted_metrics = metrics(y[accepted], pred[accepted])
        q_values = np.full(n, float(q)) if np.isscalar(q) else np.asarray(q)
        interval_hits = error[accepted] <= q_values[accepted] + 1e-12
        interval_coverage = float(interval_hits.mean())
        interval_width = float(np.mean(2 * q_values[accepted]))
        unsafe = float((error[accepted] > cfg["error_tolerance"]).mean())
    else:
        accepted_metrics = {"n": 0, "rmse": None, "mae": None, "r2": None, "bias": None}
        interval_coverage = None
        interval_width = None
        unsafe = None
    effective = float(np.sqrt(np.mean(np.where(accepted, (y - pred) ** 2, cfg["rejection_penalty"] ** 2)))) if n else None
    return {"n": n, "availability": float(accepted.mean()), "rejection_rate": float((~accepted).mean()), "all_rmse": all_metrics["rmse"], "all_mae": all_metrics["mae"], "all_r2": all_metrics["r2"], "accepted_n": int(accepted.sum()), "accepted_rmse": accepted_metrics["rmse"], "accepted_mae": accepted_metrics["mae"], "accepted_r2": accepted_metrics["r2"], "effective_rmse": effective, "interval_coverage": interval_coverage, "interval_miss_rate": None if interval_coverage is None else 1 - interval_coverage, "interval_width_mean": interval_width, "unsafe_accept_rate": unsafe}


def _intervals(validation: list[dict[str, Any]], groups: list[str], critical: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    residuals = defaultdict(list)
    by_state = defaultdict(list)
    for record in validation:
        y = record["y"]
        state = state_features(record["mask"], groups, critical)["state"]
        for method in METHODS:
            pred = record["method_predictions"][method]
            accepted = record["accepted"][method]
            if not accepted.any():
                continue
            values = np.abs(y[accepted] - pred[accepted])
            residuals[method].extend(values.tolist())
            if method == "M7_agentic":
                for key in np.unique(state[accepted]):
                    take = accepted & (state == key)
                    by_state[str(key)].extend(np.abs(y[take] - pred[take]).tolist())
    result = {}
    for method in METHODS:
        values = residuals[method]
        if not values and method == "M0_strict":
            values = residuals["M0_complete_oracle"]
        if not values:
            raise RuntimeError(f"No validation residuals for interval calibration: {method}")
        q = float(np.quantile(values, cfg["interval_confidence"], method="higher"))
        result[method] = {"global_q": q, "calibration_rows": len(values), "confidence": cfg["interval_confidence"]}
    result["M7_agentic"]["by_state"] = {key: {"q": float(np.quantile(values, cfg["interval_confidence"], method="higher")), "rows": len(values)} for key, values in by_state.items() if len(values) >= cfg["minimum_state_rows"]}
    return result


def _q_for(method: str, state: np.ndarray, intervals: dict[str, Any], cfg: dict[str, Any]) -> np.ndarray | float:
    info = intervals[method]
    if method != "M7_agentic":
        return info["global_q"]
    q = np.full(len(state), info["global_q"])
    for key, item in info.get("by_state", {}).items():
        if item["rows"] >= cfg["minimum_state_rows"]:
            q[state == key] = item["q"]
    return q


def _evaluate_record(record: dict[str, Any], intervals: dict[str, Any], groups: list[str], critical: list[str], cfg: dict[str, Any], clean_rmse: float, oracle: str) -> list[dict[str, Any]]:
    rows = []
    state = state_features(record["mask"], groups, critical)
    for method in METHODS:
        pred = record["method_predictions"][method]
        accepted = record["accepted"][method]
        q = _q_for(method, state["state"], intervals, cfg)
        item = _method_metrics(record["y"], pred, accepted, q, cfg)
        item.update({"method": method, "scenario_id": record["scenario"].id, **record["scenario"].to_dict(), "split": record["split"], "mask_sha256": record["mask_sha256"], "oracle_validation_action": oracle, "clean_rmse": clean_rmse, "degradation_rate": None if item["all_rmse"] is None or clean_rmse == 0 else (item["all_rmse"] - clean_rmse) / clean_rmse, "prediction_seconds": record["elapsed"].get(method, 0.0), "planning_seconds": record["elapsed"].get(method.replace("_rules", "_planning").replace("_agentic", "_planning"), 0.0) if method in ("M6_rules", "M7_agentic") else 0.0, "specialist_fit_seconds": record["elapsed"].get("specialist_fit", 0.0), "specialist_cache_hit": record["elapsed"].get("specialist_cache_hit", False)})
        if method in ("M6_rules", "M7_agentic"):
            actions = record["actions"][method]
            item["action_counts"] = {action: int((actions == action).sum()) for action in ACTIONS}
            item["executed_action_counts"] = {action: int((actions == action).sum()) for action in ACTIONS}
            if method == "M7_agentic":
                item["executed_action_counts"]["reject"] = int((~accepted).sum())
                for action in ACTIONS:
                    item["executed_action_counts"][action] = int(((actions == action) & accepted).sum())
            item["selection_error_rate"] = float((actions[accepted] != oracle).mean()) if accepted.any() else None
        rows.append(item)
    return rows


def _risk_coverage(record: dict[str, Any], policy: dict[str, Any], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for method in ("M1_median", "M7_agentic"):
        pred = record["method_predictions"][method]
        for level in cfg["risk_coverage_levels"]:
            threshold = policy["risk_thresholds"][str(level)]
            accepted = record["risk"] <= threshold
            item = _method_metrics(record["y"], pred, accepted, 0.0, cfg)
            rows.append({"scenario_id": record["scenario"].id, **record["scenario"].to_dict(), "split": record["split"], "method": method, "target_coverage": level, "threshold": threshold, "actual_coverage": item["availability"], "accepted_n": item["accepted_n"], "accepted_rmse": item["accepted_rmse"], "unsafe_accept_rate": item["unsafe_accept_rate"], "effective_rmse": item["effective_rmse"]})
    return rows


def _risk_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["release_lag_minutes"], row["split"], row["method"], row["target_coverage"])].append(row)
    result = []
    for (lag, split, method, target), items in sorted(grouped.items()):
        n = sum(item["accepted_n"] for item in items)
        rmse = float(np.sqrt(sum((item["accepted_rmse"] ** 2) * item["accepted_n"] for item in items if item["accepted_rmse"] is not None) / n)) if n else None
        unsafe = float(sum(item["unsafe_accept_rate"] * item["accepted_n"] for item in items if item["unsafe_accept_rate"] is not None) / n) if n else None
        result.append({"release_lag_minutes": lag, "split": split, "method": method, "target_coverage": target, "accepted_n": n, "actual_coverage": float(np.mean([item["actual_coverage"] for item in items])), "accepted_rmse": rmse, "unsafe_accept_rate": unsafe, "effective_rmse_mean": float(np.mean([item["effective_rmse"] for item in items]))})
    return result


def _block_bootstrap(records: list[dict[str, Any]], method: str, block_days: int, resamples: int, seed: int, accepted_only: bool = False) -> dict[str, Any]:
    blocks = defaultdict(lambda: [0.0, 0])
    for record in records:
        times = pd.to_datetime(record["times"]).reset_index(drop=True)
        origin = times.min().normalize()
        ids = ((times - origin).dt.total_seconds() // (block_days * 86400)).astype(int).to_numpy()
        pred = record["method_predictions"][method]
        accepted = record["accepted"][method] if accepted_only else np.isfinite(pred)
        error = (record["y"] - pred) ** 2
        for block in np.unique(ids):
            take = (ids == block) & accepted
            blocks[int(block)][0] += float(np.sum(error[take]))
            blocks[int(block)][1] += int(take.sum())
    keys = sorted(blocks)
    if len(keys) < 3:
        return {"ci_low": None, "ci_high": None, "blocks": len(keys), "resamples": resamples}
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(resamples):
        selected = rng.integers(0, len(keys), size=len(keys))
        total = sum(blocks[keys[int(i)]][0] for i in selected)
        count = sum(blocks[keys[int(i)]][1] for i in selected)
        if count:
            values.append(float(np.sqrt(total / count)))
    low, high = np.percentile(values, [2.5, 97.5]) if values else (None, None)
    return {"ci_low": None if low is None else float(low), "ci_high": None if high is None else float(high), "blocks": len(keys), "resamples": resamples}


def _summary(detail: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in detail:
        grouped[(row["release_lag_minutes"], row["mechanism"], row["ratio"], row["method"], row["split"])].append(row)
    result = []
    for key, rows in sorted(grouped.items()):
        lag, mechanism, ratio, method, split = key
        item = {"release_lag_minutes": lag, "mechanism": mechanism, "ratio": ratio, "method": method, "split": split, "n_scenarios": len(rows)}
        for field in ("all_rmse", "accepted_rmse", "effective_rmse", "availability", "rejection_rate", "interval_coverage", "interval_miss_rate", "interval_width_mean", "unsafe_accept_rate", "degradation_rate", "selection_error_rate", "prediction_seconds", "planning_seconds", "specialist_fit_seconds"):
            values = [row[field] for row in rows if row.get(field) is not None and not (field == "specialist_fit_seconds" and row.get("specialist_cache_hit"))]
            item[field + "_mean"] = float(np.mean(values)) if values else None
            item[field + "_std"] = float(np.std(values)) if values else None
            item[field + "_n"] = len(values)
        result.append(item)
    return result


def run_e3(data_root: Path, output_dir: Path, trace=None) -> dict[str, Any]:
    started = time.perf_counter()
    cfg = load_yaml("phase3.yaml")["phase3"]
    forecast = project_config()["forecast"]
    split_cfg = project_config()["split"]
    bundle = load_mendeley(data_root)
    feature_results = {}
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame["target_time"]) for item in feature_results.values()))
    scenario_list = scenarios(cfg)
    all_detail = []
    all_risk = []
    all_scenario_stats = []
    all_predictions = []
    policies = {}
    importances = {}
    intervals_all = {}
    splits = {}
    specialist_fit_summary = {}
    bootstrap_all = {}
    for lag in cfg["release_lags_minutes"]:
        if trace:
            trace.event("e3_lag", "started", release_lag_minutes=lag, scenarios=len(scenario_list))
        features = feature_results[lag]
        frame = features.frame[features.frame["target_time"].isin(common)].copy().reset_index(drop=True)
        split = chronological_split(frame, train_fraction=split_cfg["train_fraction"], validation_fraction=split_cfg["validation_fraction"], test_fraction=split_cfg["test_fraction"], purge_minutes=split_cfg["purge_minutes"])
        train = split.frame[split.frame.split == "train"].reset_index(drop=True)
        validation = split.frame[split.frame.split == "validation"].reset_index(drop=True)
        test = split.frame[split.frame.split == "test"].reset_index(drop=True)
        splits[str(lag)] = split.summary
        groups = process_groups(features.feature_names)
        importance = training_importance(train, features.feature_names, groups, cfg)
        critical = importance["order"][:cfg["critical_group_count"]]
        importances[str(lag)] = {**importance, "critical_groups": critical}
        base = fit_ridge(train[features.feature_names], train.target.to_numpy(), cfg["ridge_alpha"])
        clean_val = _base_predictions(base, validation, features.feature_names)
        clean_test = _base_predictions(base, test, features.feature_names)
        clean_rmse = float(np.sqrt(np.mean((validation.target.to_numpy() - clean_val) ** 2)))
        bank = SubsetBank(train, validation, features.feature_names, groups, importance, cfg)
        imputers = GroupImputers(train, features.feature_names, groups, cfg)
        det_cache = {"validation": {}, "test": {}}
        mice_cache = {"validation": {}, "test": {}}
        specialist_cache = {}
        specialist_prediction_cache = {"validation": {}, "test": {}}
        records = []
        for scenario_index, scenario in enumerate(scenario_list):
            if trace and scenario_index % 20 == 0:
                trace.event("e3_scenario", "progress", release_lag_minutes=lag, index=scenario_index, total=len(scenario_list), scenario=scenario.id)
            train_mask = None
            if scenario.specialist_key not in specialist_cache:
                train_mask = generate_mask(train.target_time, groups, scenario, cfg, importance["order"], _split_code("train"))
                X_train = apply_mask(train, features.feature_names, groups, train_mask)
                start = time.perf_counter()
                specialist = fit_ridge(X_train, train.target.to_numpy(), cfg["ridge_alpha"])
                fit_seconds = time.perf_counter() - start
                specialist_cache[scenario.specialist_key] = (specialist, fit_seconds)
                cache_hit = False
            else:
                specialist, fit_seconds = specialist_cache[scenario.specialist_key]
                cache_hit = True
            scenario_stats = {"release_lag_minutes": lag, **scenario.to_dict(), "specialist_cache_hit": cache_hit, "specialist_fit_seconds": 0.0 if cache_hit else fit_seconds}
            pair = {}
            for split_name, frame, clean_pred in (("validation", validation, clean_val), ("test", test, clean_test)):
                mask = generate_mask(frame.target_time, groups, scenario, cfg, importance["order"], _split_code(split_name))
                digest = mask_digest(mask)
                X = apply_mask(frame, features.feature_names, groups, mask)
                elapsed = {"specialist_fit": 0.0 if cache_hit else fit_seconds, "specialist_cache_hit": cache_hit}
                if digest not in det_cache[split_name]:
                    start = time.perf_counter(); median = predict(base, X); elapsed["M1_median"] = time.perf_counter() - start
                    start = time.perf_counter(); knn = predict(base, imputers.transform("knn", X, scenario.seed)); elapsed["M2_knn"] = time.perf_counter() - start
                    start = time.perf_counter(); fixed = bank.fixed_predict(X); elapsed["M4_fixed_subset"] = time.perf_counter() - start
                    start = time.perf_counter(); subset, subset_models = bank.predict(X, mask); elapsed["subset"] = time.perf_counter() - start
                    start = time.perf_counter(); label = bank.label_predict(X); elapsed["label_history"] = time.perf_counter() - start
                    det_cache[split_name][digest] = {"median": median, "knn": knn, "fixed": fixed, "subset": subset, "label_history": label, "subset_models": subset_models, "elapsed": elapsed.copy()}
                else:
                    cache = det_cache[split_name][digest]
                    median, knn, fixed, subset, label = [cache[key] for key in ("median", "knn", "fixed", "subset", "label_history")]
                    subset_models = cache["subset_models"]
                    elapsed.update({key: value for key, value in cache["elapsed"].items() if key not in ("specialist_fit", "specialist_cache_hit")})
                mice_key = (digest, scenario.seed)
                if mice_key not in mice_cache[split_name]:
                    start = time.perf_counter(); mice = predict(base, imputers.transform("mice", X, scenario.seed)); elapsed["M3_mice"] = time.perf_counter() - start
                    mice_cache[split_name][mice_key] = (mice, elapsed["M3_mice"])
                else:
                    mice, elapsed["M3_mice"] = mice_cache[split_name][mice_key]
                specialist_key = (digest, scenario.specialist_key)
                if specialist_key not in specialist_prediction_cache[split_name]:
                    start = time.perf_counter(); specialist_pred = predict(specialist, X); elapsed["M5_specialist"] = time.perf_counter() - start
                    specialist_prediction_cache[split_name][specialist_key] = (specialist_pred, elapsed["M5_specialist"])
                else:
                    specialist_pred, elapsed["M5_specialist"] = specialist_prediction_cache[split_name][specialist_key]
                candidates = {"median": median, "knn": knn, "mice": mice, "subset": subset, "label_history": label}
                state = state_features(mask, groups, critical)
                rule_start = time.perf_counter()
                rule = rule_actions(state["missing_fraction"], cfg)
                rule_pred = select_predictions(candidates, rule)
                elapsed["M6_planning"] = time.perf_counter() - rule_start
                action_times = {"median": elapsed.get("M1_median", 0.0), "knn": elapsed.get("M2_knn", 0.0), "mice": elapsed.get("M3_mice", 0.0)}
                elapsed["M6_rules"] = elapsed["M6_planning"] + sum(action_times[action] * float((rule == action).mean()) for action in action_times)
                strict = np.where(mask.any(axis=1), np.nan, clean_pred)
                method_predictions = {"M0_complete_oracle": clean_pred, "M0_strict": strict, "M1_median": median, "M2_knn": knn, "M3_mice": mice, "M4_fixed_subset": fixed, "M5_specialist": specialist_pred, "M6_rules": rule_pred}
                accepted = {method: np.isfinite(pred) for method, pred in method_predictions.items()}
                record = {"release_lag_minutes": lag, "scenario": scenario, "split": split_name, "mask": mask, "mask_sha256": digest, "y": frame.target.to_numpy(), "times": frame.target_time.reset_index(drop=True), "predictions": candidates, "method_predictions": method_predictions, "accepted": accepted, "actions": {"M6_rules": rule}, "elapsed": elapsed, "subset_models": subset_models, "clean_pred": clean_pred}
                pair[split_name] = record
                scenario_stats[split_name] = mask_stats(mask, groups)
            records.append(pair)
            all_scenario_stats.append(scenario_stats)
        validation_records = [pair["validation"] for pair in records]
        policy = calibrate_policy(validation_records, groups, critical, clean_rmse, cfg)
        policies[str(lag)] = policy
        for pair in records:
            for split_name, record in pair.items():
                plan_start = time.perf_counter()
                actions, state = adaptive_actions(record["mask"], groups, critical, policy)
                record["risk"] = risk_scores(record["predictions"], state, clean_rmse, cfg)
                accepted = record["risk"] <= policy["rejection_threshold"]
                record["method_predictions"]["M7_agentic"] = select_predictions(record["predictions"], actions)
                record["elapsed"]["M7_planning"] = time.perf_counter() - plan_start
                record["elapsed"]["M7_agentic"] = record["elapsed"]["M7_planning"] + sum(record["elapsed"].get(key, 0.0) for key in ("M1_median", "M2_knn", "M3_mice", "subset", "label_history"))
                record["accepted"]["M7_agentic"] = accepted
                record["actions"]["M7_agentic"] = actions
        intervals = _intervals(validation_records, groups, critical, cfg)
        intervals_all[str(lag)] = intervals
        for pair in records:
            oracle = oracle_action(pair["validation"]["predictions"], pair["validation"]["y"])
            for split_name, record in pair.items():
                for row in _evaluate_record(record, intervals, groups, critical, cfg, clean_rmse, oracle):
                    row["release_lag_minutes"] = lag
                    all_detail.append(row)
                for row in _risk_coverage(record, policy, cfg):
                    row["release_lag_minutes"] = lag
                    all_risk.append(row)
            test_record = pair["test"]
            state = state_features(test_record["mask"], groups, critical)
            pred_frame = pd.DataFrame({"release_lag_minutes": lag, "scenario_id": test_record["scenario"].id, "mechanism": test_record["scenario"].mechanism, "ratio": test_record["scenario"].ratio, "seed": test_record["scenario"].seed, "variant": test_record["scenario"].variant, "window_hours": test_record["scenario"].window_hours, "tier": test_record["scenario"].tier, "target_time": test_record["times"], "y_true": test_record["y"], "mask_sha256": test_record["mask_sha256"], "missing_fraction": state["missing_fraction"], "critical_fraction": state["critical_fraction"], "risk_score": test_record["risk"], "m0_clean": test_record["method_predictions"]["M0_complete_oracle"], "m0_strict": test_record["method_predictions"]["M0_strict"], "m1": test_record["method_predictions"]["M1_median"], "m2": test_record["method_predictions"]["M2_knn"], "m3": test_record["method_predictions"]["M3_mice"], "m4": test_record["method_predictions"]["M4_fixed_subset"], "m5": test_record["method_predictions"]["M5_specialist"], "m6": test_record["method_predictions"]["M6_rules"], "m7": test_record["method_predictions"]["M7_agentic"], "m6_action": test_record["actions"]["M6_rules"], "m7_action": test_record["actions"]["M7_agentic"], "m7_accepted": test_record["accepted"]["M7_agentic"], "subset_model": test_record["subset_models"]})
            all_predictions.append(pred_frame)
        specialist_fit_summary[str(lag)] = {"unique_models": len(specialist_cache), "fit_seconds_total": float(sum(item[1] for item in specialist_cache.values())), "fit_seconds_mean": float(np.mean([item[1] for item in specialist_cache.values()]))}
        test_records = [pair["test"] for pair in records]
        bootstrap_all[str(lag)] = {method: _block_bootstrap(test_records, method, 7, 200, 42) for method in ("M0_complete_oracle", "M1_median", "M2_knn", "M3_mice", "M4_fixed_subset", "M5_specialist", "M6_rules", "M7_agentic")}
        bootstrap_all[str(lag)]["M7_agentic_accepted"] = _block_bootstrap(test_records, "M7_agentic", 7, 200, 42, accepted_only=True)
        if trace:
            trace.event("e3_lag", "completed", release_lag_minutes=lag, scenarios=len(records), specialist_models=len(specialist_cache), knn_reference_rows=imputers.knn_reference_rows, mice_training_mask_fraction=imputers.training_mask_fraction)
    summary = _summary(all_detail)
    risk_summary = _risk_summary(all_risk)
    elapsed = time.perf_counter() - started
    result = {"phase": "phase3_adaptation", "experiment": "E3", "config": cfg, "common_target_rows": len(common), "splits": splits, "methods": METHODS, "scenario_count": len(scenario_list), "importance": importances, "policy": policies, "intervals": intervals_all, "specialist_fit_summary": specialist_fit_summary, "block_bootstrap": bootstrap_all, "scenario_stats": all_scenario_stats, "detail": all_detail, "summary": summary, "risk_coverage": all_risk, "risk_coverage_summary": risk_summary, "elapsed_seconds": elapsed, "data_sha256": sha256(bundle.raw_files["first"]), "notes": ["M0_complete_oracle uses clean inputs and is an upper reference, not a missingness strategy.", "M0_strict rejects any row with a masked physical sensor group.", "M5 is a scenario-specific specialist trained on training-only simulated masks; it knows the scenario pattern.", "M6 is a fixed rule; M7 is a deterministic validation-calibrated capability planner, not an LLM.", "M7 policy and intervals use validation only; test labels are never used for selection or calibration.", "MICE is one posterior-sampled chained-equation chain with two sweeps; it is not multiple imputation uncertainty.", "Artificial masks are controlled simulations, not observed sensor failures; no cross-device claim."]}
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "e3_results.json", result)
    pd.DataFrame(summary).to_csv(output_dir / "e3_summary.csv", index=False)
    pd.DataFrame(all_detail).to_csv(output_dir / "e3_detail.csv", index=False)
    pd.DataFrame(all_risk).to_csv(output_dir / "e3_risk_coverage.csv", index=False)
    pd.DataFrame(risk_summary).to_csv(output_dir / "e3_risk_coverage_summary.csv", index=False)
    write_json(output_dir / "e3_block_bootstrap.json", bootstrap_all)
    scenario_rows = []
    for item in all_scenario_stats:
        flat = {key: value for key, value in item.items() if key not in ("validation", "test")}
        for split_name in ("validation", "test"):
            stats = item[split_name]
            flat.update({f"{split_name}_{key}": stats[key] for key in ("missing_fraction", "rows_with_missing_fraction", "mask_sha256")})
            flat[f"{split_name}_always_missing_groups"] = ",".join(stats["always_missing_groups"])
        scenario_rows.append(flat)
    pd.DataFrame(scenario_rows).to_csv(output_dir / "e3_scenarios.csv", index=False)
    write_json(output_dir / "e3_policy.json", policies)
    write_json(output_dir / "e3_importance.json", importances)
    pd.concat(all_predictions, ignore_index=True).to_csv(output_dir / "e3_test_predictions.csv.gz", index=False, compression="gzip", float_format="%.8f")
    return result
