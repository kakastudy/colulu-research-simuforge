import time
from typing import Any

import numpy as np

from ..config import load_yaml
from ..evaluation.metrics import metrics
from ..registry import Registry
from ..transfer.strategies import agent_selection, fit_fine_tune, fit_scratch, make_context, predict_strategy, rule_selection
from .statistics import block_errors


BASE = ["T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral"]
VARIANTS = ["A0_full", "A1_no_capability", "A3_no_transfer_agent", "A8_rules"]


def run_transfer(fold: dict[str, Any], feature_names: list[str], cfg: dict[str, Any], lag: int, registry: Registry) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    train, adapt, test = fold["train"], fold["validation"], fold["test"]
    phase2 = load_yaml("phase2.yaml")["phase2"]
    start = time.perf_counter()
    context = make_context(train[feature_names], train.target.to_numpy(), adapt[feature_names], phase2["source_ridge_alpha"], phase2["coral_regularization"])
    context_seconds = time.perf_counter() - start
    rows = []; blocks = []; efficiency = []
    for budget in cfg["target_label_budgets"]:
        budget_n = int(len(adapt) * budget)
        for seed in cfg["seeds"]:
            rng = np.random.default_rng(seed)
            selected = np.sort(rng.choice(len(adapt), size=budget_n, replace=False)) if budget_n else np.array([], dtype=int)
            X = adapt.iloc[selected][feature_names]; y = adapt.iloc[selected].target.to_numpy()
            fit_start = time.perf_counter(); scratch = fit_scratch(context, X, y, phase2["scratch_ridge_alpha"]); scratch_seconds = time.perf_counter() - fit_start
            fit_start = time.perf_counter(); fine_tune = fit_fine_tune(context, X, y, phase2["residual_ridge_alpha"]); fine_tune_seconds = time.perf_counter() - fit_start
            fitted = {"T0_from_scratch": scratch, "T2_fine_tune": fine_tune}
            fit_seconds = {"T0_from_scratch": scratch_seconds, "T2_fine_tune": fine_tune_seconds}
            total_fit_seconds = scratch_seconds + fine_tune_seconds
            predictions = {}; selected_plans = {}; planning_seconds = {}
            for strategy in BASE:
                if budget_n == 0 and strategy in ("T0_from_scratch", "T2_fine_tune"):
                    continue
                predictions[strategy] = predict_strategy(strategy, context, test[feature_names], fitted)
            start = time.perf_counter()
            full, full_plan = agent_selection(context, X, y, budget_n, phase2["shift_threshold"], phase2["min_internal_selection_labels"], phase2["internal_train_fraction"], phase2["scratch_ridge_alpha"], phase2["residual_ridge_alpha"], registry.model("ridge"), phase2["transfer_tools"])
            planning_seconds["A0_full"] = time.perf_counter() - start
            start = time.perf_counter()
            stripped = {**registry.model("ridge"), "model_type": "unknown", "transfer_capability": "not_evaluated"}
            stripped_strategy, stripped_plan = agent_selection(context, X, y, budget_n, phase2["shift_threshold"], phase2["min_internal_selection_labels"], phase2["internal_train_fraction"], phase2["scratch_ridge_alpha"], phase2["residual_ridge_alpha"], stripped, [])
            planning_seconds["A1_no_capability"] = time.perf_counter() - start
            start = time.perf_counter(); rule = rule_selection(budget_n, context.shift, phase2["shift_threshold"]); planning_seconds["A8_rules"] = time.perf_counter() - start
            start = time.perf_counter(); fixed = ("T1_direct", ["fixed_direct_transfer"]); planning_seconds["A3_no_transfer_agent"] = time.perf_counter() - start
            selected_plans = {"A0_full": (full, full_plan), "A1_no_capability": (stripped_strategy, stripped_plan), "A3_no_transfer_agent": fixed, "A8_rules": (rule, ["fixed_budget_shift_rule"])}
            for variant, (strategy, plan) in selected_plans.items():
                predictions[variant] = predictions[strategy]
            for strategy in BASE + VARIANTS:
                available = strategy in predictions
                test_metrics = metrics(test.target.to_numpy(), predictions[strategy]) if available else {"n": len(test), "rmse": None, "mae": None, "r2": None, "bias": None}
                row = {"release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "budget_n": budget_n, "seed": seed, "variant": strategy, "available": available, **test_metrics, "shift_mean": context.shift["mean_shift"], "shift_covariance": context.shift["covariance_shift"], "fit_seconds": fit_seconds.get(selected_plans.get(strategy, (strategy, []))[0]) if available else None, "fit_seconds_total": total_fit_seconds, "context_seconds": context_seconds, "planning_seconds": planning_seconds.get(strategy, 0.0), "selected_strategy": selected_plans.get(strategy, (strategy, []))[0] if available else None, "plan": selected_plans.get(strategy, (strategy, []))[1] if available else [], "tool_calls": len(selected_plans.get(strategy, (strategy, []))[1]) if available else 0}
                if available and "T0_from_scratch" in predictions:
                    scratch = metrics(test.target.to_numpy(), predictions["T0_from_scratch"])["rmse"]
                    row["negative_transfer_vs_scratch"] = float(row["rmse"] > scratch)
                    row["relative_rmse_vs_scratch"] = float(row["rmse"] / scratch - 1) if scratch else None
                else:
                    row["negative_transfer_vs_scratch"] = None; row["relative_rmse_vs_scratch"] = None
                if available:
                    direct = metrics(test.target.to_numpy(), predictions["T1_direct"])["rmse"]
                    row["negative_transfer_vs_direct"] = float(row["rmse"] > direct)
                else:
                    row["negative_transfer_vs_direct"] = None
                rows.append(row)
            for item in block_errors(test.target_time, test.target.to_numpy(), predictions, cfg["block_days"]):
                blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "seed": seed, **item})
            efficiency.append({"component": "transfer", "release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "seed": seed, "context_seconds": context_seconds, "fit_seconds": total_fit_seconds, "fit_seconds_by_strategy": fit_seconds, "planning_seconds": planning_seconds.get("A0_full", 0.0), "planning_seconds_by_variant": planning_seconds, "tool_calls": len(full_plan), "selected_strategy": full})
    return rows, blocks, efficiency
