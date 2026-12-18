import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..evaluation.metrics import metrics
from ..provenance import sha256, write_json
from ..registry import Registry
from .strategies import agent_selection, fit_fine_tune, fit_scratch, make_context, predict_strategy, rule_selection


STRATEGIES = ["T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral", "T5_rule_selection", "T6_agent_selection"]
BASE_STRATEGIES = STRATEGIES[:5]


def _split_transfer(frame: pd.DataFrame, cfg: dict[str, Any]):
    n = len(frame)
    source_end = int(n * cfg["source_fraction"])
    target = frame.iloc[source_end:].reset_index(drop=True)
    adapt_end = int(len(target) * cfg["target_adaptation_fraction"])
    val_end = adapt_end + int(len(target) * cfg["target_validation_fraction"])
    return frame.iloc[:source_end].copy(), target.iloc[:adapt_end].copy(), target.iloc[adapt_end:val_end].copy(), target.iloc[val_end:].copy()


def _e2_prediction_frame(test: pd.DataFrame, lag: int, budget: float, budget_n: int, seed: int, predictions: dict[str, np.ndarray], selected: dict[str, str], oracle: str) -> pd.DataFrame:
    frame = test[["target_time", "origin_time", "target"]].reset_index(drop=True).rename(columns={"target": "y_true"})
    frame["release_lag_minutes"] = lag; frame["budget_fraction"] = budget; frame["budget_n"] = budget_n; frame["seed"] = seed; frame["split"] = "test"; frame["oracle_validation_strategy"] = oracle
    for strategy in STRATEGIES:
        if strategy in predictions:
            frame[strategy] = predictions[strategy]
        elif strategy in selected and selected[strategy] in predictions:
            frame[strategy] = predictions[selected[strategy]]
        else:
            frame[strategy] = np.nan
    for strategy, base in selected.items(): frame[f"{strategy}_selected"] = base
    return frame


def run_e2(data_root: Path, output_dir: Path, prediction_path: Path | None = None) -> dict[str, Any]:
    cfg = load_yaml("phase2.yaml")["phase2"]
    forecast = project_config()["forecast"]
    bundle = load_mendeley(data_root)
    registry = Registry()
    rows = []
    splits = {}
    feature_results = {}
    prediction_frames = []
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common_targets = set.intersection(*(set(item.frame["target_time"]) for item in feature_results.values()))
    for lag in cfg["release_lags_minutes"]:
        features = feature_results[lag]
        aligned = features.frame[features.frame["target_time"].isin(common_targets)].copy().reset_index(drop=True)
        source, adapt, validation, test = _split_transfer(aligned, cfg)
        X_cols = features.feature_names
        splits[str(lag)] = {name: {"rows": len(frame), "start": str(frame.target_time.min()), "end": str(frame.target_time.max())} for name, frame in (("source", source), ("target_adaptation", adapt), ("target_validation", validation), ("target_test", test))}
        context = make_context(source[X_cols], source.target.to_numpy(), adapt[X_cols], source_alpha=cfg["source_ridge_alpha"], coral_regularization=cfg["coral_regularization"])
        for budget in cfg["target_label_budgets"]:
            budget_n = int(len(adapt) * budget)
            for seed in cfg["seeds"]:
                rng = np.random.default_rng(seed)
                selected = np.sort(rng.choice(len(adapt), size=budget_n, replace=False)) if budget_n else np.array([], dtype=int)
                selected_X = adapt.iloc[selected][X_cols]
                selected_y = adapt.iloc[selected].target.to_numpy()
                fitted = {"T0_from_scratch": fit_scratch(context, selected_X, selected_y, cfg["scratch_ridge_alpha"]), "T2_fine_tune": fit_fine_tune(context, selected_X, selected_y, cfg["residual_ridge_alpha"])}
                strategy_metrics = {}; test_predictions = {}
                for strategy in BASE_STRATEGIES:
                    if strategy in ("T0_from_scratch", "T2_fine_tune") and budget_n == 0:
                        strategy_metrics[strategy] = {"available": False}
                        continue
                    start = time.perf_counter()
                    val_pred = predict_strategy(strategy, context, validation[X_cols], fitted)
                    test_pred = predict_strategy(strategy, context, test[X_cols], fitted)
                    elapsed = time.perf_counter() - start
                    strategy_metrics[strategy] = {"available": True, "validation": metrics(validation.target.to_numpy(), val_pred), "test": metrics(test.target.to_numpy(), test_pred), "elapsed_seconds": elapsed}
                    if prediction_path is not None: test_predictions[strategy] = test_pred
                oracle = min([s for s in BASE_STRATEGIES if strategy_metrics[s]["available"]], key=lambda s: strategy_metrics[s]["validation"]["rmse"])
                rule = rule_selection(budget_n, context.shift, cfg["shift_threshold"])
                agent, plan = agent_selection(context, selected_X, selected_y, budget_n, cfg["shift_threshold"], cfg["min_internal_selection_labels"], cfg["internal_train_fraction"], cfg["scratch_ridge_alpha"], cfg["residual_ridge_alpha"], registry.model(cfg["base_model"]), cfg["transfer_tools"])
                if prediction_path is not None: prediction_frames.append(_e2_prediction_frame(test, lag, budget, budget_n, seed, test_predictions, {"T5_rule_selection": rule, "T6_agent_selection": agent}, oracle))
                for strategy, selected_strategy in (("T5_rule_selection", rule), ("T6_agent_selection", agent)):
                    strategy_metrics[strategy] = {**strategy_metrics[selected_strategy], "selected_strategy": selected_strategy, "selection_correct_vs_validation_oracle": float(selected_strategy == oracle), "plan": plan if strategy.startswith("T6") else ["fixed_budget_shift_rule"]}
                for strategy in STRATEGIES:
                    row = {"release_lag_minutes": lag, "budget_fraction": budget, "budget_n": budget_n, "seed": seed, "strategy": strategy, "source_model": cfg["base_model"], "shift": context.shift, "oracle_validation_strategy": oracle, **strategy_metrics[strategy]}
                    if strategy_metrics[strategy]["available"] and strategy_metrics["T0_from_scratch"]["available"]:
                        row["negative_transfer_vs_scratch"] = float(strategy_metrics[strategy]["test"]["rmse"] > strategy_metrics["T0_from_scratch"]["test"]["rmse"])
                        row["relative_rmse_vs_scratch"] = float(strategy_metrics[strategy]["test"]["rmse"] / strategy_metrics["T0_from_scratch"]["test"]["rmse"] - 1)
                    else:
                        row["negative_transfer_vs_scratch"] = None
                        row["relative_rmse_vs_scratch"] = None
                    if strategy_metrics[strategy]["available"]:
                        row["negative_transfer_vs_direct"] = float(strategy_metrics[strategy]["test"]["rmse"] > strategy_metrics["T1_direct"]["test"]["rmse"])
                    else:
                        row["negative_transfer_vs_direct"] = None
                    rows.append(row)
    summary = []
    for lag in cfg["release_lags_minutes"]:
        for budget in cfg["target_label_budgets"]:
            for strategy in STRATEGIES:
                subset = [row for row in rows if row["release_lag_minutes"] == lag and row["budget_fraction"] == budget and row["strategy"] == strategy and row["available"]]
                if not subset:
                    summary.append({"release_lag_minutes": lag, "budget_fraction": budget, "strategy": strategy, "available": False, "budget_n": int(splits[str(lag)]["target_adaptation"]["rows"] * budget)})
                    continue
                test_rmse = [row["test"]["rmse"] for row in subset]
                summary.append({"release_lag_minutes": lag, "budget_fraction": budget, "budget_n": subset[0]["budget_n"], "strategy": strategy, "available": True, "test_rmse_mean": float(np.mean(test_rmse)), "test_rmse_std": float(np.std(test_rmse)), "test_mae_mean": float(np.mean([row["test"]["mae"] for row in subset])), "negative_transfer_vs_scratch_rate": float(np.mean([row["negative_transfer_vs_scratch"] for row in subset if row["negative_transfer_vs_scratch"] is not None])) if any(row["negative_transfer_vs_scratch"] is not None for row in subset) else None, "negative_transfer_vs_direct_rate": float(np.mean([row["negative_transfer_vs_direct"] for row in subset if row["negative_transfer_vs_direct"] is not None])), "selection_correct_rate": float(np.mean([row["selection_correct_vs_validation_oracle"] for row in subset if "selection_correct_vs_validation_oracle" in row])) if any("selection_correct_vs_validation_oracle" in row for row in subset) else None})
    result = {"phase": "phase2_transfer", "experiment": "E2", "config": cfg, "common_target_rows": len(common_targets), "splits": splits, "rows": rows, "summary": summary, "data_sha256": sha256(bundle.raw_files["first"]), "model_capability": registry.model(cfg["base_model"]), "notes": ["T0 is unavailable at 0% target labels.", "T5 is a fixed rule baseline; T6 is a deterministic capability-aware planner, not an LLM.", "Oracle is used only for retrospective strategy-selection analysis; it is not a deployable baseline.", "Target validation/test labels are not used to fit or select T5/T6; T6 uses only its selected adaptation labels for an internal chronological holdout."]}
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "e2_results.json", result)
    pd.DataFrame(summary).to_csv(output_dir / "e2_summary.csv", index=False)
    if prediction_path is not None:
        prediction_path.parent.mkdir(parents=True, exist_ok=True)
        predictions = pd.concat(prediction_frames, ignore_index=True)
        keys = ["release_lag_minutes", "budget_fraction", "seed", "target_time"]
        if predictions.duplicated(keys).any(): raise ValueError("Duplicate E2 prediction keys")
        predictions.to_csv(prediction_path, index=False, compression="gzip", float_format="%.12g")
    return result
