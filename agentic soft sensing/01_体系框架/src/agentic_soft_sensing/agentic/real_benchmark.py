import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..ablation.missing import E6Imputers, calibrate_missing, scenario_grid, select_actions
from ..ablation.statistics import aggregate_metrics, block_errors, holm_adjust, paired_bootstrap, rolling_folds
from ..adaptation.missingness import Scenario, apply_mask, generate_mask, mask_digest, process_groups
from ..adaptation.strategies import LABEL_HISTORY, GroupImputers, fit_ridge, predict, training_importance
from ..config import PROJECT_ROOT, load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..evaluation.metrics import metrics
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from ..registry import Registry
from ..transfer.strategies import agent_selection, fit_fine_tune, fit_scratch, make_context, predict_strategy, rule_selection
from .feedback import missing_grid_name, optimize_real_from_development, transfer_grid_name
from .planner import LLMPlanner, RulePlanner
from .policies import conservative_missing_policy, conservative_transfer, select_transfer_from_evidence
from .workflow import AgenticWorkflow
from ..system.real_experiment import run_p3_real


TRANSFER_VARIANTS = ("legacy_A0", "A0_conservative", "A1_no_capability", "A3_direct", "A8_rules", "T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral")
MISSING_VARIANTS = ("legacy_A0", "A0_conservative", "A2_no_feature_knowledge", "A4_median", "A8_rules", "M1_median", "M2_knn", "M3_label_history", "M3_mice")
TRANSFER_EXPORT = TRANSFER_VARIANTS
MISSING_EXPORT = MISSING_VARIANTS


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def _prediction_frame(test: pd.DataFrame, metadata: dict[str, Any], outputs: dict[str, np.ndarray], primary: tuple[str, ...], grid: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame({"target_time": test.target_time.to_numpy(), "origin_time": test.origin_time.to_numpy(), "y_true": test.target.to_numpy(dtype=float)})
    for key, value in metadata.items():
        frame[key] = value
    for key in [*primary, *grid]:
        if key in outputs:
            frame[key] = np.asarray(outputs[key], dtype=float)
        else:
            frame[key] = np.nan
    return frame


def _write_predictions(path: Path, frames: list[pd.DataFrame], selected: str, primary: tuple[str, ...]) -> dict[str, Any]:
    if not frames:
        raise ValueError("No test predictions to export")
    for frame in frames:
        if selected not in frame:
            raise ValueError(f"Selected feedback variant has no predictions: {selected}")
        frame["A0_optimized"] = frame[selected]
    columns = [key for key in frames[0].columns if key in primary or key in ("target_time", "origin_time", "y_true", "release_lag_minutes", "fold", "budget_fraction", "budget_n", "seed", "scenario_id", "mechanism", "ratio", "mask_sha256", "A0_optimized")]
    combined = pd.concat(frames, ignore_index=True)[columns]
    if combined.duplicated([key for key in ("release_lag_minutes", "fold", "budget_fraction", "scenario_id", "seed", "target_time") if key in combined]).any():
        raise ValueError("Duplicate prediction rows in focused benchmark")
    combined.to_csv(path, index=False, compression="gzip", float_format="%.12g")
    return {"path": str(path), "rows": len(combined), "selected_grid_variant": selected, "variants": [key for key in columns if key in primary or key == "A0_optimized"], "format": "wide; y_true and each variant as a column; NaN means method unavailable or rejected"}


def _frames(data_root: Path, cfg: dict[str, Any]):
    bundle = load_mendeley(data_root); forecast = project_config()["forecast"]
    frames = {}
    for lag in cfg["release_lags_minutes"]:
        frames[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame.target_time) for item in frames.values()))
    return bundle, {lag: item.frame[item.frame.target_time.isin(common)].reset_index(drop=True) for lag, item in frames.items()}, next(iter(frames.values())).feature_names


def _transfer(folds, feature_names, cfg, lag, registry):
    phase2 = load_yaml("phase2.yaml")["phase2"]
    rows = []; blocks = []; prediction_frames = []
    for fold in folds:
        train, adapt, test = fold["train"], fold["validation"], fold["test"]
        context = make_context(train[feature_names], train.target.to_numpy(), adapt[feature_names], phase2["source_ridge_alpha"], phase2["coral_regularization"])
        for budget in cfg["target_label_budgets"]:
            budget_n = int(len(adapt) * budget)
            for seed in cfg["seeds"]:
                rng = np.random.default_rng(seed)
                selected = np.sort(rng.choice(len(adapt), size=budget_n, replace=False)) if budget_n else np.array([], dtype=int)
                X = adapt.iloc[selected][feature_names]; y = adapt.iloc[selected].target.to_numpy()
                fitted = {"T0_from_scratch": fit_scratch(context, X, y, phase2["scratch_ridge_alpha"]), "T2_fine_tune": fit_fine_tune(context, X, y, phase2["residual_ridge_alpha"])}
                predictions = {strategy: predict_strategy(strategy, context, test[feature_names], fitted) for strategy in ("T1_direct", "T3_feature_alignment", "T4_coral")}
                if budget_n:
                    predictions["T0_from_scratch"] = predict_strategy("T0_from_scratch", context, test[feature_names], fitted)
                    predictions["T2_fine_tune"] = predict_strategy("T2_fine_tune", context, test[feature_names], fitted)
                start = time.perf_counter(); legacy, legacy_plan = agent_selection(context, X, y, budget_n, phase2["shift_threshold"], phase2["min_internal_selection_labels"], phase2["internal_train_fraction"], phase2["scratch_ridge_alpha"], phase2["residual_ridge_alpha"], registry.model("ridge"), phase2["transfer_tools"]); legacy_seconds = time.perf_counter() - start
                stripped = {**registry.model("ridge"), "model_type": "unknown", "transfer_capability": "not_evaluated"}
                start = time.perf_counter(); no_cap, no_cap_plan = agent_selection(context, X, y, budget_n, phase2["shift_threshold"], phase2["min_internal_selection_labels"], phase2["internal_train_fraction"], phase2["scratch_ridge_alpha"], phase2["residual_ridge_alpha"], stripped, []); no_cap_seconds = time.perf_counter() - start
                v2_manifest = {**registry.model("ridge"), "transfer_capability": "parameter_residual", "capability_evidence": "E2 parameter residual Ridge implementation and tests; Mendeley single asset only"}
                start = time.perf_counter(); conservative, conservative_plan, evidence = conservative_transfer(context, X, y, budget_n, phase2, v2_manifest, phase2["transfer_tools"], float(cfg.get("transfer_minimum_improvement", .02)), int(cfg.get("transfer_chronological_blocks", 3)), int(cfg.get("transfer_minimum_block_wins", 2)), int(cfg.get("transfer_minimum_target_labels", 10))); conservative_seconds = time.perf_counter() - start
                rule = rule_selection(budget_n, context.shift, phase2["shift_threshold"])
                selected_plans = {"legacy_A0": (legacy, legacy_plan, legacy_seconds), "A0_conservative": (conservative, conservative_plan, conservative_seconds), "A1_no_capability": (no_cap, no_cap_plan, no_cap_seconds), "A3_direct": ("T1_direct", ["fixed_direct"], 0.0), "A8_rules": (rule, ["fixed_budget_shift_rule"], 0.0)}
                for policy in cfg["feedback"]["transfer_grid"]:
                    strategy = select_transfer_from_evidence(evidence, budget_n, float(policy["minimum_improvement"]), int(policy["minimum_block_wins"]), int(policy["minimum_target_labels"]))
                    selected_plans[transfer_grid_name(policy)] = (strategy, ["feedback_grid_selection_from_validation_evidence"], 0.0)
                outputs = {}
                for variant, (strategy, plan, elapsed) in selected_plans.items():
                    if strategy in predictions:
                        outputs[variant] = predictions[strategy]
                for strategy in ("T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral"):
                    if strategy in predictions:
                        outputs[strategy] = predictions[strategy]
                direct_rmse = metrics(test.target.to_numpy(), outputs["T1_direct"])["rmse"]
                scratch_rmse = metrics(test.target.to_numpy(), outputs["T0_from_scratch"])["rmse"] if "T0_from_scratch" in outputs else None
                for variant in [*TRANSFER_VARIANTS, *(transfer_grid_name(policy) for policy in cfg["feedback"]["transfer_grid"])]:
                    strategy, plan, elapsed = selected_plans.get(variant, (variant, [], 0.0))
                    available = variant in outputs
                    output_metrics = metrics(test.target.to_numpy(), outputs[variant]) if available else {"n": len(test), "rmse": None, "mae": None, "r2": None, "bias": None}
                    row = {"release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "budget_n": budget_n, "seed": seed, "variant": variant, "available": available, "selected_strategy": strategy if available else None, "plan": plan, "planning_seconds": elapsed, "shift_mean": context.shift["mean_shift"], "shift_covariance": context.shift["covariance_shift"], **output_metrics}
                    row["negative_transfer_vs_direct"] = float(row["rmse"] > direct_rmse) if available else None
                    row["negative_transfer_vs_scratch"] = float(row["rmse"] > scratch_rmse) if available and scratch_rmse is not None else None
                    if variant == "A0_conservative": row["selection_evidence"] = evidence
                    rows.append(row)
                for item in block_errors(test.target_time, test.target.to_numpy(), outputs, cfg["block_days"]):
                    blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "seed": seed, **item})
                prediction_frames.append(_prediction_frame(test, {"release_lag_minutes": lag, "fold": fold["fold"], "budget_fraction": budget, "budget_n": budget_n, "seed": seed}, outputs, TRANSFER_EXPORT, [transfer_grid_name(policy) for policy in cfg["feedback"]["transfer_grid"]]))
    return rows, blocks, prediction_frames


def _scenario_grid(cfg):
    phase6 = load_yaml("phase6.yaml")["phase6"]
    return scenario_grid({**phase6, "missing_mechanisms": cfg["missing_mechanisms"], "missing_ratios": cfg["missing_ratios"], "seeds": cfg["seeds"]})


def _selected(predictions, actions):
    output = np.empty(len(actions), dtype=float)
    for action in ("median", "knn", "label_history"):
        take = actions == action
        if take.any(): output[take] = predictions[action][take]
    return output


def _missing(folds, feature_names, cfg, lag):
    phase3 = load_yaml("phase3.yaml")["phase3"]; phase6 = load_yaml("phase6.yaml")["phase6"]
    rows = []; blocks = []; policies = []; prediction_frames = []
    for fold in folds:
        train, validation, test = fold["train"], fold["validation"], fold["test"]
        groups = process_groups(feature_names); importance = training_importance(train, feature_names, groups, {**phase3, "importance_permutations": int(cfg.get("importance_permutations", 2))}); critical = importance["order"][:phase6["critical_group_count"]]
        base = fit_ridge(train[feature_names], train.target.to_numpy(), 1.0); history = fit_ridge(train[LABEL_HISTORY], train.target.to_numpy(), 1.0); imputers = E6Imputers(train, feature_names, phase6)
        mice = GroupImputers(train, feature_names, groups, phase3) if cfg.get("include_mice_baseline", True) else None
        records = []
        for scenario in _scenario_grid(cfg):
            val_mask = generate_mask(validation.target_time, groups, scenario, phase3, importance["order"], 1)
            test_mask = generate_mask(test.target_time, groups, scenario, phase3, importance["order"], 2)
            val_X = apply_mask(validation, feature_names, groups, val_mask); test_X = apply_mask(test, feature_names, groups, test_mask)
            val_knn = imputers.transform(val_X); test_knn = imputers.transform(test_X)
            val_predictions = {"median": predict(base, val_X), "knn": predict(base, val_knn), "label_history": predict(history, val_X[LABEL_HISTORY])}
            test_predictions = {"median": predict(base, test_X), "knn": predict(base, test_knn), "label_history": predict(history, test_X[LABEL_HISTORY])}
            if mice is not None:
                test_predictions["mice"] = predict(base, mice.transform("mice", test_X, scenario.seed))
            records.append({"scenario": scenario, "mask": val_mask, "test_mask": test_mask, "y": validation.target.to_numpy(), "predictions": val_predictions, "test_predictions": test_predictions, "mask_sha256": mask_digest(test_mask)})
        legacy = calibrate_missing(records, groups, critical, phase6); no_knowledge = calibrate_missing(records, groups, [], phase6)
        conservative = conservative_missing_policy(legacy, records, groups, critical, float(cfg.get("missing_minimum_improvement", .02)), int(cfg.get("missing_minimum_state_rows", 50)))
        grid_policies = {missing_grid_name(policy): conservative_missing_policy(legacy, records, groups, critical, float(policy["minimum_improvement"]), int(policy["minimum_state_rows"])) for policy in cfg["feedback"]["missing_grid"]}
        policies.append({"release_lag_minutes": lag, "fold": fold["fold"], "legacy": legacy, "conservative": conservative, "grid": grid_policies})
        for record in records:
            scenario = record["scenario"]; mask = record["test_mask"]; preds = record["test_predictions"]
            actions = {"legacy_A0": select_actions(legacy, mask, groups), "A0_conservative": select_actions(conservative, mask, groups), "A2_no_feature_knowledge": select_actions(no_knowledge, mask, groups), "A4_median": np.full(len(test), "median", dtype=object), "A8_rules": np.where(mask.mean(axis=1) <= phase6["rule_missing_threshold"] + 1e-12, "median", "knn")}
            actions.update({name: select_actions(policy, mask, groups) for name, policy in grid_policies.items()})
            outputs = {variant: _selected(preds, selected) for variant, selected in actions.items()}; outputs.update({"M1_median": preds["median"], "M2_knn": preds["knn"], "M3_label_history": preds["label_history"]})
            if "mice" in preds:
                outputs["M3_mice"] = preds["mice"]
            knn_rmse = metrics(test.target.to_numpy(), outputs["M2_knn"])["rmse"]
            for variant, output in outputs.items():
                fixed_action = {"M1_median": "median", "M2_knn": "knn", "M3_label_history": "label_history", "M3_mice": "mice"}.get(variant)
                action_counts = {action: int((actions[variant] == action).sum()) for action in ("median", "knn", "label_history")} if variant in actions else {fixed_action: len(test)}
                row = {"release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "mechanism": scenario.mechanism, "ratio": scenario.ratio, "seed": scenario.seed, "variant": variant, "available": True, **metrics(test.target.to_numpy(), output), "unsafe_rate": float((np.abs(test.target.to_numpy() - output) > .25).mean()), "mask_sha256": record["mask_sha256"], "action_counts": action_counts, "negative_vs_knn": metrics(test.target.to_numpy(), output)["rmse"] > knn_rmse}
                rows.append(row)
            for item in block_errors(test.target_time, test.target.to_numpy(), outputs, cfg["block_days"]):
                blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "mechanism": scenario.mechanism, "ratio": scenario.ratio, "seed": scenario.seed, **item})
            prediction_frames.append(_prediction_frame(test, {"release_lag_minutes": lag, "fold": fold["fold"], "scenario_id": scenario.id, "mechanism": scenario.mechanism, "ratio": scenario.ratio, "seed": scenario.seed, "mask_sha256": record["mask_sha256"]}, outputs, MISSING_EXPORT, [missing_grid_name(policy) for policy in cfg["feedback"]["missing_grid"]]))
    return rows, blocks, policies, prediction_frames


def run_real_focused(data_root: Path, output_dir: Path) -> dict[str, Any]:
    started = time.perf_counter(); agentic = load_yaml("agentic.yaml")["agentic"]; cfg = {**agentic["real_benchmark"], "feedback": agentic["feedback"]}; output_dir.mkdir(parents=True, exist_ok=True)
    bundle, frames, feature_names = _frames(data_root, cfg); registry = Registry(); transfer_rows = []; transfer_blocks = []; missing_rows = []; missing_blocks = []; policies = []; splits = {}; transfer_frames = []; missing_frames = []
    for lag, frame in frames.items():
        folds = rolling_folds(frame, cfg["rolling_train_end_fractions"], cfg["rolling_validation_fraction"], cfg["rolling_test_fraction"])
        splits[str(lag)] = {str(fold["fold"]): fold["summary"] for fold in folds}
        rows, blocks, predictions = _transfer(folds, feature_names, cfg, lag, registry); transfer_rows.extend(rows); transfer_blocks.extend(blocks); transfer_frames.extend(predictions)
        rows, blocks, fold_policies, predictions = _missing(folds, feature_names, cfg, lag); missing_rows.extend(rows); missing_blocks.extend(blocks); policies.extend(fold_policies); missing_frames.extend(predictions)
    feedback = optimize_real_from_development(transfer_rows, missing_rows, cfg["feedback"])
    prediction_exports = {"transfer": _write_predictions(output_dir / "agentic_transfer_predictions.csv.gz", transfer_frames, feedback["transfer"]["selected_variant"], TRANSFER_EXPORT), "missing": _write_predictions(output_dir / "agentic_missing_predictions.csv.gz", missing_frames, feedback["missing"]["selected_variant"], MISSING_EXPORT)}
    for rows, blocks, variant in ((transfer_rows, transfer_blocks, feedback["transfer"]["selected_variant"]), (missing_rows, missing_blocks, feedback["missing"]["selected_variant"])):
        rows.extend([{**row, "variant": "A0_optimized", "selected_grid_variant": variant} for row in rows if row["variant"] == variant])
        blocks.extend([{**row, "variant": "A0_optimized", "selected_grid_variant": variant} for row in blocks if row["variant"] == variant])
    transfer_summary = aggregate_metrics(transfer_rows, ["release_lag_minutes", "budget_fraction", "variant"], ["rmse", "mae", "r2", "negative_transfer_vs_direct", "negative_transfer_vs_scratch", "planning_seconds"])
    missing_summary = aggregate_metrics(missing_rows, ["release_lag_minutes", "mechanism", "ratio", "variant"], ["rmse", "mae", "unsafe_rate", "negative_vs_knn"])
    statistics = []
    for lag in cfg["release_lags_minutes"]:
        for budget in cfg["target_label_budgets"]:
            subset = [row for row in transfer_blocks if row["release_lag_minutes"] == lag and row["budget_fraction"] == budget]
            for variant in ("A0_conservative", "A0_optimized"):
                for baseline in ("A3_direct", "legacy_A0"):
                    statistics.append({"component": "transfer", "release_lag_minutes": lag, "budget_fraction": budget, **paired_bootstrap(subset, baseline, variant, cfg["bootstrap_resamples"], cfg["bootstrap_seed"], cfg["minimum_blocks_per_fold"])})
        for mechanism in cfg["missing_mechanisms"]:
            for ratio in cfg["missing_ratios"]:
                subset = [row for row in missing_blocks if row["release_lag_minutes"] == lag and row["mechanism"] == mechanism and row["ratio"] == ratio]
                for variant in ("A0_conservative", "A0_optimized"):
                    for baseline in ("M2_knn", "legacy_A0"):
                        statistics.append({"component": "missingness", "release_lag_minutes": lag, "mechanism": mechanism, "ratio": ratio, **paired_bootstrap(subset, baseline, variant, cfg["bootstrap_resamples"], cfg["bootstrap_seed"], cfg["minimum_blocks_per_fold"])})
    statistics = holm_adjust(statistics, ["component", "release_lag_minutes", "budget_fraction", "mechanism", "ratio"])
    result = {"run_id": utc_now(), "phase": "agentic_v2_real_focused_ablation", "evidence_kind": "single_device_time_split", "config": cfg, "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "data_sha256": {key: sha256(path) for key, path in bundle.raw_files.items()}, "splits": splits, "transfer_rows": transfer_rows, "transfer_summary": transfer_summary, "missing_rows": missing_rows, "missing_summary": missing_summary, "statistics": statistics, "policies": policies, "feedback": feedback, "transfer_variants": [*TRANSFER_VARIANTS, *(transfer_grid_name(policy) for policy in cfg["feedback"]["transfer_grid"]), "A0_optimized"], "missing_variants": [*MISSING_VARIANTS, *(missing_grid_name(policy) for policy in cfg["feedback"]["missing_grid"]), "A0_optimized"], "prediction_exports": prediction_exports, "baseline_aliases": {"M3_mice": "Original E3 M3: MICE baseline, evaluated as fixed imputation; not an A0 candidate", "M3_label_history": "Legacy E6 label-history alias; not MICE; retained for comparison only", "M1_median": "Original E3 M1 median imputation", "M2_knn": "Original E3 M2 KNN imputation"}, "elapsed_seconds": time.perf_counter() - started, "privacy": {"industrial_data_sent": False, "llm_used": False}, "notes": ["Mendeley single asset only; not cross-device or cross-process evidence.", "Transfer and missing actions are selected using chronological validation evidence only; test labels are evaluation-only for action performance.", "Policy grid selection uses development folds 0/1; fold 2 is holdout and never used to select the grid policy.", "A0_conservative is the initial 2%/2-block/10-label transfer and 2%/50-row missing policy; A0_optimized is selected from the development feedback grid.", "Focused missing ratios include 10/20/30/50%; M3_mice is distinct from the legacy M3_label_history alias; A0 action set remains median/KNN/label_history.", "This focused run covers T0–T4 transfer, M1–M3 fixed baselines and all five E6 missing mechanisms; it does not replace full E6 lifecycle/model-family experiments."]}
    write_json(output_dir / "agentic_real_focused_results.json", result)
    _csv(output_dir / "agentic_transfer_detail.csv", transfer_rows); _csv(output_dir / "agentic_transfer_summary.csv", transfer_summary); _csv(output_dir / "agentic_missing_detail.csv", missing_rows); _csv(output_dir / "agentic_missing_summary.csv", missing_summary); _csv(output_dir / "agentic_real_statistics.csv", statistics)
    return result


def run_real_replay(data_root: Path, output_dir: Path, client=None, trace=None) -> dict[str, Any]:
    planner = LLMPlanner(client) if client is not None else RulePlanner()
    cfg = load_yaml("agentic.yaml")["agentic"]
    result = run_p3_real(data_root, output_dir, trace=trace, workflow_factory=lambda: AgenticWorkflow(planner, "A0_full"), workflow_info={"name": "AgenticWorkflow_v2", "literal_llm": client is not None, "industrial_observations_sent": False, "generic_plan_only": True, "transfer_policy": cfg["transfer"], "missing_policy": cfg["missing"], "admission_runtime": cfg.get("admission_runtime", {}), "workflow_variant": "A0_full", "optimized_policy_passed": False, "feedback_source": "config mirrors real focused development folds 0/1; fold 2 holdout; optimized policy object is not passed to this A0_full replay"})
    result["llm_calls"] = planner.calls if isinstance(planner, LLMPlanner) else []
    result["run_id"] = utc_now(); result["source_hashes"] = source_hashes(PROJECT_ROOT); result["environment"] = environment()
    write_json(output_dir / "agentic_real_replay_results.json", result)
    return result
