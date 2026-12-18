from typing import Any

import numpy as np
import pandas as pd

from ..adaptation.missingness import process_groups
from ..adaptation.strategies import fit_ridge, predict
from ..config import load_yaml
from ..intelligence.diagnosis import causal_residual_signal, fit_diagnosis_stats
from ..lifecycle.events import drift_metrics, drift_signal, inject_lifecycle_events, propagate_label_history
from ..lifecycle.experiment import _simulate
from .statistics import block_errors
from .variants import lifecycle_config


def run_lifecycle(fold: dict[str, Any], feature_names: list[str], importance: dict[str, Any], cfg: dict[str, Any], lag: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[pd.DataFrame], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    train, validation, test = fold["train"], fold["validation"], fold["test"]
    base_cfg = load_yaml("phase5.yaml")["phase5"]
    base_cfg = {**base_cfg, "event_length_rows": cfg["lifecycle_event_length_rows"], "event_start_jitter_rows": cfg["lifecycle_event_jitter_rows"], "chunk_rows": cfg["lifecycle_chunk_rows"]}
    groups = process_groups(feature_names)
    base = fit_ridge(train[feature_names], train.target.to_numpy(), base_cfg["ridge_alpha"])
    clean_val_raw = predict(base, validation[feature_names])
    clean_val_pred = np.clip(clean_val_raw, base_cfg["physical_min"], base_cfg["physical_max"])
    interval_q = float(np.quantile(np.abs(validation.target.to_numpy() - clean_val_pred), base_cfg["interval_confidence"], method="higher"))
    clean_val_residual = causal_residual_signal(validation, clean_val_raw, validation.target.to_numpy(), lag, base_cfg)
    residual_threshold = max(float(np.quantile(np.abs(clean_val_residual), .99)) * base_cfg["drift_residual_multiplier"], .05)
    stats = fit_diagnosis_stats(train, groups, residual_threshold, importance["order"][:8], residual_baseline=float(np.median(clean_val_residual)))
    rows = []; blocks = []; decisions = []; predictions = []; drift_rows = []; events = []; efficiency = []
    for scenario in cfg["lifecycle_scenarios"]:
        seeds = cfg["lifecycle_clean_seeds"] if scenario == "clean" else cfg["seeds"]
        for seed in seeds:
            if scenario == "stress":
                injected = inject_lifecycle_events(test, feature_names, groups, importance["order"], stats, base_cfg, seed)
                X, y, truth, event_ids, specs = injected["X"], injected["y"], injected["truth"], injected["event_ids"], injected["events"]
                if base_cfg["propagate_label_history"]:
                    X = propagate_label_history(pd.concat([train, validation], ignore_index=True), test, X, y, lag)
            else:
                X = test[feature_names].reset_index(drop=True); y = test.target.to_numpy(); truth = np.full(len(test), "normal", dtype=object); event_ids = np.full(len(test), -1, dtype=int); specs = []
            base_raw = predict(base, X); base_pred = np.clip(base_raw, base_cfg["physical_min"], base_cfg["physical_max"])
            combined = pd.concat([validation[["target_time", "origin_time"]], test[["target_time", "origin_time"]]], ignore_index=True)
            residual_all = causal_residual_signal(combined, np.concatenate([clean_val_raw, base_raw]), np.concatenate([validation.target.to_numpy(), y]), lag, base_cfg)
            drift = drift_signal(X, groups, stats, residual_all[len(validation):], base_cfg)
            drift_metric, event_rows = drift_metrics(drift["persistent"], truth, specs, base_cfg["drift_pre_window_rows"], drift)
            drift_rows.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, **drift_metric})
            for item in event_rows:
                events.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, **item})
            outputs = {}
            for variant in cfg["lifecycle_variants"]:
                strategy, variant_cfg = lifecycle_config(variant, base_cfg)
                variant_q = interval_q if variant_cfg.get("uncertainty_enabled", True) else None
                result = _simulate(strategy, train, validation, test, X, y, base, base_pred, feature_names, drift, variant_q, variant_cfg, lag, seed)
                outputs[variant] = result["predictions"]
                excluded = {"predictions", "versions", "decisions", "chunks", "post_deploy", "rollbacks", "version_history", "model_cards", "output_fallback_details"}
                row = {"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, "strategy": strategy, "uncertainty_enabled": variant_cfg.get("uncertainty_enabled", True), "gate_mode": variant_cfg.get("gate_mode", "independent") if strategy == "S5_gated" else "strategy_default", "rollback_enabled": variant_cfg.get("rollback_enabled", True) if strategy == "S5_gated" else False, "planner": variant_cfg.get("lifecycle_planner", "drift") if strategy == "S5_gated" else strategy, **{key: value for key, value in result.items() if key not in excluded}, "rmse": result["metrics"]["rmse"], "mae": result["metrics"]["mae"], "r2": result["metrics"]["r2"], "bias": result["metrics"]["bias"], "n": result["metrics"]["n"]}
                rows.append(row)
                for item in result["decisions"]:
                    decisions.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, **item})
                for item in result["post_deploy"]:
                    decisions.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, "action": "post_deploy", **item})
                for item in result["rollbacks"]:
                    decisions.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, "action": "rollback_evaluation", **item})
                efficiency.append({"component": "lifecycle", "release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, "elapsed_seconds": result["elapsed_seconds"], "prediction_seconds": result["prediction_elapsed_seconds"], "adaptation_seconds": result["adaptation_elapsed_seconds"], "planning_seconds": result.get("planning_elapsed_seconds", 0.0), "operator_seconds": result.get("operator_elapsed_seconds", 0.0), "mean_inference_ms_per_row": result["mean_inference_ms_per_row"], "mean_adaptation_seconds_per_proposal": result["mean_adaptation_seconds_per_proposal"], "tool_calls": result["tool_calls"], "sandbox_failures": result["sandbox_failures"]})
                predictions.append(pd.DataFrame({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, "variant": variant, "target_time": test.target_time, "origin_time": test.origin_time, "y_true": y, "truth": truth, "event_id": event_ids, "base_raw_prediction": base_raw, "base_prediction": base_pred, "prediction": result["predictions"], "version": result["versions"], "drift_flag": drift["persistent"]}))
            for item in block_errors(test.target_time, y, outputs, cfg["block_days"]):
                blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario": scenario, "seed": seed, **item})
    return rows, blocks, decisions, predictions, drift_rows, events, efficiency
