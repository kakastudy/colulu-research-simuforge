import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd
from threadpoolctl import threadpool_limits

from ..adaptation.missingness import process_groups
from ..adaptation.strategies import training_importance
from ..config import load_yaml, project_config
from ..data.audit import audit_zju
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley, load_zju
from ..provenance import sha256, write_json
from ..registry import Registry
from .efficiency import measure
from .lifecycle import run_lifecycle
from .missing import run_missing
from .models import run_models
from .operators import operator_benchmark, retrieval_benchmark
from .statistics import aggregate_metrics, holm_adjust, paired_bootstrap, rolling_folds
from .transfer import run_transfer
from .variants import variant_catalog


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def _external(data_root: Path) -> dict[str, Any]:
    try:
        bundle = load_zju(data_root); audit = audit_zju(bundle)
    except (FileNotFoundError, OSError) as exc:
        return {"dataset": "zju_ironmaking", "status": "unavailable", "reason": f"{type(exc).__name__}: {exc}", "cross_device_run": False}
    blockers = []
    if not audit["checks"]["units_known"]: blockers.append("target_and_process_units_unknown")
    if not audit["checks"]["label_release_time_available"]: blockers.append("label_release_time_unavailable")
    if not audit["checks"]["timezone_known"]: blockers.append("timezone_unknown")
    if not audit["former_si"]["construction_known"] or not audit["former_si"]["availability_known"]: blockers.append("former_si_construction_and_availability_unknown")
    return {"dataset": "zju_ironmaking", "status": "blocked_semantic_availability" if blockers else "ready", "cross_device_run": False, "rows": audit["workbook"]["rows"], "checks": audit["checks"], "former_si": audit["former_si"], "blockers": blockers, "files": audit["files"], "note": "Audit only; E6 does not merge ZJU with Mendeley or claim cross-device transfer."}


def _comparisons(cfg: dict[str, Any], transfer_blocks, missing_blocks, model_blocks, lifecycle_blocks) -> list[dict[str, Any]]:
    rows = []
    def add(component, subset, baseline, variants, context):
        for variant in variants:
            row = paired_bootstrap(subset, baseline, variant, cfg["bootstrap_resamples"], cfg["bootstrap_seed"], cfg["minimum_blocks_per_fold"], cfg["confidence"])
            rows.append({"component": component, **context, **row})
    for lag in cfg["release_lags_minutes"]:
        for budget in cfg["target_label_budgets"]:
            subset = [row for row in transfer_blocks if row["release_lag_minutes"] == lag and row["budget_fraction"] == budget]
            add("transfer", subset, "A0_full", ["A1_no_capability", "A3_no_transfer_agent", "A8_rules"], {"release_lag_minutes": lag, "budget_fraction": budget})
        for mechanism in cfg["missing_mechanisms"]:
            for ratio in cfg["missing_ratios"]:
                subset = [row for row in missing_blocks if row["release_lag_minutes"] == lag and row["mechanism"] == mechanism and row["ratio"] == ratio]
                add("missingness", subset, "A0_full", ["A2_no_feature_knowledge", "A4_no_adaptation_agent", "A8_rules", "M2_knn"], {"release_lag_minutes": lag, "mechanism": mechanism, "ratio": ratio})
        subset = [row for row in model_blocks if row["release_lag_minutes"] == lag]
        add("model_family", subset, "ridge", [model for model in cfg["model_families"] if model != "ridge"], {"release_lag_minutes": lag})
        for scenario in cfg["lifecycle_scenarios"]:
            subset = [row for row in lifecycle_blocks if row["release_lag_minutes"] == lag and row["scenario"] == scenario]
            add("lifecycle", subset, "A0_full", [variant for variant in cfg["lifecycle_variants"] if variant != "A0_full"], {"release_lag_minutes": lag, "scenario": scenario})
    return holm_adjust(rows, ["component", "release_lag_minutes", "scenario", "budget_fraction", "mechanism", "ratio"])


@threadpool_limits.wrap(limits=1)
def run_e6(data_root: Path, output_dir: Path, trace=None, llm_client=None) -> dict[str, Any]:
    started = time.perf_counter(); cfg = load_yaml("phase6.yaml")["phase6"]; project = project_config(); forecast = project["forecast"]
    output_dir.mkdir(parents=True, exist_ok=True)
    registry = Registry(); bundle = load_mendeley(data_root)
    feature_results = {}
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame.target_time) for item in feature_results.values()))
    retrieval, retrieval_summary = retrieval_benchmark(registry)
    operators, llm = operator_benchmark(registry, llm_client)
    operator_summary = aggregate_metrics(operators, ["variant"], ["plan_correct", "dependency_complete", "planned_tool_calls", "executed_tool_calls", "execution_success", "downstream_available", "planning_seconds", "operator_execution_seconds"])
    transfer = []; transfer_blocks = []; missing = []; missing_blocks = []; models = []; model_blocks = []; lifecycle = []; lifecycle_blocks = []; lifecycle_decisions = []; predictions = []; drift = []; events = []; efficiency = []; resources = []; splits = {}; importance_summary = {}; policies = {}; thresholds = {}
    for lag in cfg["release_lags_minutes"]:
        features = feature_results[lag]; frame = features.frame[features.frame.target_time.isin(common)].copy().reset_index(drop=True)
        folds = rolling_folds(frame, cfg["rolling_train_end_fractions"], cfg["rolling_validation_fraction"], cfg["rolling_test_fraction"])
        splits[str(lag)] = {str(fold["fold"]): fold["summary"] for fold in folds}
        for fold in folds:
            key = f"{lag}:{fold['fold']}"
            if trace: trace.event("e6_fold", "started", release_lag_minutes=lag, fold=fold["fold"])
            groups = process_groups(features.feature_names)
            importance_cfg = {**cfg, "ridge_alpha": 1.0}
            importance = training_importance(fold["train"], features.feature_names, groups, importance_cfg)
            importance_summary[key] = {"order": importance["order"], "critical_groups": importance["order"][:cfg["critical_group_count"]], "training_rows": importance["training_rows"]}
            for component, function in (("transfer", lambda: run_transfer(fold, features.feature_names, cfg, lag, registry)), ("missingness", lambda: run_missing(fold, features.feature_names, importance, cfg, lag)), ("model_family", lambda: run_models(fold, features.feature_names, cfg, lag, registry)), ("lifecycle", lambda: run_lifecycle(fold, features.feature_names, importance, cfg, lag))):
                with measure() as resource:
                    output = function()
                resources.append({"component": component, "release_lag_minutes": lag, "fold": fold["fold"], **resource})
                if trace: trace.event("e6_component", "completed", component=component, release_lag_minutes=lag, fold=fold["fold"], wall_seconds=resource["wall_seconds"])
                if component == "transfer":
                    detail, blocks, cost = output; transfer.extend(detail); transfer_blocks.extend(blocks); efficiency.extend(cost)
                elif component == "missingness":
                    detail, blocks, cost, policy = output; missing.extend(detail); missing_blocks.extend(blocks); efficiency.extend(cost); policies[key] = policy
                elif component == "model_family":
                    detail, blocks, cost, regime_thresholds = output; models.extend(detail); model_blocks.extend(blocks); efficiency.extend(cost); thresholds[key] = regime_thresholds
                else:
                    detail, blocks, decisions, frames, drift_detail, event_detail, cost = output; lifecycle.extend(detail); lifecycle_blocks.extend(blocks); lifecycle_decisions.extend(decisions); predictions.extend(frames); drift.extend(drift_detail); events.extend(event_detail); efficiency.extend(cost)
            if trace: trace.event("e6_fold", "completed", release_lag_minutes=lag, fold=fold["fold"])
    transfer_summary = aggregate_metrics(transfer, ["release_lag_minutes", "budget_fraction", "variant"], ["rmse", "mae", "r2", "negative_transfer_vs_scratch", "negative_transfer_vs_direct", "planning_seconds", "fit_seconds"])
    missing_summary = aggregate_metrics(missing, ["release_lag_minutes", "mechanism", "ratio", "variant"], ["rmse", "mae", "unsafe_rate", "planning_seconds", "operator_seconds"])
    model_summary = aggregate_metrics(models, ["release_lag_minutes", "model", "axis", "regime"], ["rmse", "mae", "r2", "bias", "unsafe_rate", "fit_seconds", "prediction_seconds", "mean_inference_ms_per_row"])
    lifecycle_summary = aggregate_metrics(lifecycle, ["release_lag_minutes", "scenario", "variant"], ["rmse", "mae", "unsafe_rate", "interval_coverage", "updates", "wrong_update_rate", "active_wrong_update_rate", "rollback_count", "rollback_success_rate", "gate_rejections", "proposal_rejections", "output_gate_fallbacks", "version_switches", "human_interventions", "mean_inference_ms_per_row", "mean_adaptation_seconds_per_proposal", "planning_elapsed_seconds", "operator_elapsed_seconds", "tool_calls", "rollback_suppressed"])
    statistics = _comparisons(cfg, transfer_blocks, missing_blocks, model_blocks, lifecycle_blocks)
    external = _external(data_root)
    result = {"phase": "e6_ablation_generalization_efficiency", "experiment": "E6", "config": {"phase6": cfg, "phase2": load_yaml("phase2.yaml")["phase2"], "phase3": load_yaml("phase3.yaml")["phase3"], "phase5": load_yaml("phase5.yaml")["phase5"], "forecast": forecast}, "common_target_rows": len(common), "splits": splits, "variants": variant_catalog(), "retrieval": retrieval, "retrieval_summary": retrieval_summary, "operators": operators, "operator_summary": operator_summary, "llm": llm, "transfer": transfer, "transfer_summary": transfer_summary, "missingness": missing, "missingness_summary": missing_summary, "models": models, "model_summary": model_summary, "lifecycle": lifecycle, "lifecycle_summary": lifecycle_summary, "lifecycle_decisions": lifecycle_decisions, "drift": drift, "events": events, "statistics": statistics, "efficiency": efficiency, "resources": resources, "importance": importance_summary, "missing_policies": policies, "regime_thresholds": thresholds, "external_readiness": external, "elapsed_seconds": time.perf_counter() - started, "data_sha256": sha256(bundle.raw_files["first"]), "notes": ["A0 is a deterministic capability-aware orchestration, not an LLM; A8 is a runnable deterministic-to-fixed-rule proxy. Literal LLM-to-rule is opt-in and is not run unless a callable is explicitly injected.", "A9 generates plans but executes no professional tools; downstream numerical prediction is explicitly unavailable.", "Rolling tests are disjoint across folds; training expands chronologically. Validation is the target adaptation pool and is not part of the held-out test.", "Missingness is simulated and grouped at process-feature level; no observed industrial failure labels are claimed.", "Operating regimes are train-only quantile proxies on released Si history and hot-blast temperature, not expert state labels.", "Paired bootstrap uses 7-day blocks stratified by fold and averages repeated seeds within paired blocks; Holm correction is reported within each component/condition family.", "ZJU is audited for external readiness only; target units, timezone, label release and Fomer SI construction/availability remain unverified."]}
    _csv(output_dir / "e6_retrieval.csv", retrieval); _csv(output_dir / "e6_transfer_detail.csv", transfer); _csv(output_dir / "e6_transfer_summary.csv", transfer_summary); _csv(output_dir / "e6_missing_detail.csv", missing); _csv(output_dir / "e6_missing_summary.csv", missing_summary); _csv(output_dir / "e6_model_detail.csv", models); _csv(output_dir / "e6_model_summary.csv", model_summary); _csv(output_dir / "e6_lifecycle_detail.csv", lifecycle); _csv(output_dir / "e6_lifecycle_summary.csv", lifecycle_summary); _csv(output_dir / "e6_lifecycle_decisions.csv", lifecycle_decisions); _csv(output_dir / "e6_operator.csv", operators); _csv(output_dir / "e6_operator_summary.csv", operator_summary); _csv(output_dir / "e6_statistics.csv", statistics); _csv(output_dir / "e6_efficiency.csv", efficiency); _csv(output_dir / "e6_resources.csv", resources); _csv(output_dir / "e6_drift.csv", drift); _csv(output_dir / "e6_events.csv", events)
    if llm["literal_comparison"]: _csv(output_dir / "e6_llm_operator.csv", llm["literal_comparison"])
    if predictions: pd.concat(predictions, ignore_index=True).to_csv(output_dir / "e6_lifecycle_predictions.csv.gz", index=False, compression="gzip")
    write_json(output_dir / "e6_results.json", result)
    return result
