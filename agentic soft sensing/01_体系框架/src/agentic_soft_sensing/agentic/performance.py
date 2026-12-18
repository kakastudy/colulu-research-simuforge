"""Offline, source-traceable performance evaluation for E1-E6 and Agentic v2."""

import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd

from ..ablation.statistics import holm_adjust
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from ..config import DEFAULT_DATA_ROOT, PROJECT_ROOT
from ..transfer.experiment import STRATEGIES as HIST_E2, run_e2


TRANSFER_PRIMARY = ("A0_optimized", "A0_conservative", "A3_direct", "legacy_A0", "A8_rules", "T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral")
MISSING_PRIMARY = ("A0_optimized", "A0_conservative", "A2_no_feature_knowledge", "A4_median", "A8_rules", "legacy_A0", "M1_median", "M2_knn", "M3_mice", "M3_label_history")
HIST_E3 = {"m0_clean": "M0_clean", "m0_strict": "M0_strict", "m1": "M1_median", "m2": "M2_knn", "m3": "M3_mice", "m4": "M4_subset", "m5": "M5_specialist", "m6": "M6_rules", "m7": "M7_agent"}


def score(y, prediction, unsafe_tolerance: float = .25, physical_bounds: tuple[float, float] = (0.0, 5.0)) -> dict[str, Any]:
    y = np.asarray(y, dtype=float).reshape(-1); prediction = np.asarray(prediction, dtype=float).reshape(-1)
    if len(y) != len(prediction):
        raise ValueError("Observed and predicted arrays must align")
    finite = np.isfinite(y) & np.isfinite(prediction); n = int(finite.sum())
    output = {"n_total": int(len(y)), "n": n, "availability": float(n / len(y)) if len(y) else None, "rmse": None, "mae": None, "r2": None, "bias": None, "pearson": None, "slope": None, "intercept": None, "unsafe_rate": None, "max_abs_error": None, "physical_violation_count": None, "physical_violation_rate": None}
    if not n:
        return output
    a = y[finite]; b = prediction[finite]; error = b - a
    violations = int(((b < physical_bounds[0]) | (b > physical_bounds[1])).sum())
    output.update(rmse=float(np.sqrt(np.mean(error ** 2))), mae=float(np.mean(np.abs(error))), bias=float(np.mean(error)), unsafe_rate=float(np.mean(np.abs(error) > unsafe_tolerance)), max_abs_error=float(np.max(np.abs(error))), physical_violation_count=violations, physical_violation_rate=float(violations / n))
    if n >= 2 and np.var(a) > 0:
        output["r2"] = float(1 - np.sum(error ** 2) / np.sum((a - a.mean()) ** 2))
    if n >= 2 and np.var(a) > 0 and np.var(b) > 0:
        output["pearson"] = float(np.corrcoef(a, b)[0, 1]); slope, intercept = np.polyfit(a, b, 1); output["slope"] = float(slope); output["intercept"] = float(intercept)
    return output


def _blocks(frame: pd.DataFrame, variant: str, baseline: str | None = None, block_days: int = 7) -> dict[Any, list[tuple[int, float, float]]]:
    work = frame[["target_time", "y_true", variant] + ([baseline] if baseline and baseline != variant else []) + (["fold"] if "fold" in frame else [])].copy()
    work["target_time"] = pd.to_datetime(work["target_time"])
    if "fold" not in work:
        work["fold"] = 0
    work = work.dropna(subset=["y_true", variant] + ([baseline] if baseline and baseline != variant else []))
    if work.empty:
        return {}
    work["variant_sse"] = (work["y_true"] - work[variant]) ** 2
    work["baseline_sse"] = (work["y_true"] - work[baseline]) ** 2 if baseline and baseline != variant else 0.0
    grouped = {}
    for fold, group in work.groupby("fold", sort=True):
        group = group.copy(); group["block"] = ((group.target_time - group.target_time.min().normalize()).dt.total_seconds() // (block_days * 86400)).astype(int)
        per_target = group.groupby(["block", "target_time"], sort=True)[["variant_sse", "baseline_sse"]].mean().reset_index()
        grouped[int(fold)] = [(int(item["n"]), float(item["variant_sse"]), float(item["baseline_sse"])) for _, item in per_target.groupby("block", sort=True).agg(n=("target_time", "size"), variant_sse=("variant_sse", "sum"), baseline_sse=("baseline_sse", "sum")).reset_index().iterrows()]
    return grouped


def bootstrap_rmse(frame: pd.DataFrame, variant: str, baseline: str | None = None, resamples: int = 1000, seed: int = 2026, minimum_blocks: int = 3) -> dict[str, Any]:
    blocks = _blocks(frame, variant, baseline)
    folds = sorted(blocks); count = sum(len(items) for items in blocks.values())
    result = {"n_folds": len(folds), "n_blocks": count, "delta_rmse": None, "ci_low": None, "ci_high": None, "p_value": None, "p_holm": None, "resamples": resamples, "status": "insufficient_blocks"}
    if not folds or any(len(blocks[fold]) < minimum_blocks for fold in folds):
        return result
    def metric(selected):
        n = sum(item[0] for item in selected); alt = sum(item[1] for item in selected); base = sum(item[2] for item in selected)
        return float(np.sqrt(alt / n) - (np.sqrt(base / n) if baseline and baseline != variant else 0.0))
    all_blocks = [item for fold in folds for item in blocks[fold]]
    observed = metric(all_blocks); rng = np.random.default_rng(seed); samples = []
    for _ in range(resamples):
        selected = []
        for fold in folds:
            items = blocks[fold]; selected.extend(items[int(i)] for i in rng.integers(0, len(items), size=len(items)))
        samples.append(metric(selected))
    low, high = np.percentile(samples, [2.5, 97.5]); positive = sum(value >= 0 for value in samples); negative = sum(value <= 0 for value in samples)
    p = min(1.0, 2 * min((positive + 1) / (resamples + 1), (negative + 1) / (resamples + 1))) if baseline and baseline != variant else None
    result.update(delta_rmse=observed, ci_low=float(low), ci_high=float(high), p_value=p, status="ok")
    return result


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _row(experiment: str, protocol: str, source: str, variant: str, metrics: dict[str, Any] | None = None, **meta) -> dict[str, Any]:
    return {"experiment": experiment, "protocol": protocol, "source": source, "variant": variant, **meta, **(metrics or {})}


def _sample(frame: pd.DataFrame, experiment: str, protocol: str, source: str, variants: dict[str, str], max_rows: int | None = None, extra: dict[str, Any] | None = None) -> list[pd.DataFrame]:
    output = []
    frame = frame.sort_values("target_time").reset_index(drop=True)
    if max_rows:
        frame = frame.iloc[:max_rows]
    for column, name in variants.items():
        if column not in frame:
            continue
        item = pd.DataFrame({"experiment": experiment, "protocol": protocol, "source": source, "variant": name, "target_time": frame.target_time, "y_true": frame.y_true, "y_pred": frame[column]})
        for key in ("release_lag_minutes", "fold", "seed", "scenario", "scenario_id", "mechanism", "ratio", "budget_fraction", "truth", "event_id", "version", "interval_lower", "interval_upper", "e3_action", "e3_accepted"):
            if key in frame:
                item[key] = frame[key]
        if "predicted_class" in frame:
            item["predicted_class"] = frame["predicted_class"]
        if extra:
            for key, value in extra.items(): item[key] = value
        output.append(item)
    return output


def collect(project: Path = PROJECT_ROOT, data_root: Path | None = None) -> dict[str, Any]:
    root = project / "reports"; v2 = root / "agentic_v2"; metrics_rows = []; samples = []; audits = []; data = {}
    baseline = pd.read_csv(root / "phase1" / "test_predictions.csv", parse_dates=["target_time", "origin_time"])
    for (lag, variant), frame in baseline.groupby(["release_lag_minutes", "model_id"], sort=True):
        metrics_rows.append(_row("baseline", "historical_70_15_15", "phase1/test_predictions.csv", variant, score(frame.y_true, frame.y_pred), release_lag_minutes=int(lag), split="test"))
    data["baseline"] = baseline
    samples.extend(_sample(baseline[(baseline.release_lag_minutes == 0) & (baseline.model_id == "ridge")], "baseline", "historical_70_15_15", "phase1", {"y_pred": "ridge"}, extra={"scenario": "clean"}))
    samples.extend(_sample(baseline[(baseline.release_lag_minutes == 120) & (baseline.model_id == "ridge")], "baseline", "historical_70_15_15", "phase1", {"y_pred": "ridge"}, extra={"scenario": "clean"}))

    e2 = _read_json(root / "phase2" / "e2_results.json")
    for row in e2["summary"]:
        metrics_rows.append(_row("E2", "historical_single_time_split", "phase2/e2_results.json", row["strategy"], {"n": e2["splits"][str(row["release_lag_minutes"])]["target_test"]["rows"] if row.get("available") else 0, "target_budget_n": row.get("budget_n"), "rmse": row.get("test_rmse_mean"), "mae": row.get("test_mae_mean"), "rmse_std": row.get("test_rmse_std"), "availability": 1.0 if row.get("available") else 0.0, "negative_transfer_vs_direct": row.get("negative_transfer_vs_direct_rate"), "selection_correct": row.get("selection_correct_rate")}, release_lag_minutes=row["release_lag_minutes"], budget_fraction=row["budget_fraction"], split="test"))
    data["e2"] = e2
    e2_path = root / "performance_audit" / "historical_e2_test_predictions.csv.gz"
    if not e2_path.exists() and (root / "phase2" / "e2_test_predictions.csv.gz").exists(): e2_path = root / "phase2" / "e2_test_predictions.csv.gz"
    if not e2_path.exists():
        e2_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory() as temporary:
            run_e2(data_root or (project.parent / "data" if (project.parent / "data").exists() else DEFAULT_DATA_ROOT), Path(temporary), prediction_path=e2_path)
    e2_raw = pd.read_csv(e2_path, parse_dates=["target_time", "origin_time"]); data["e2_raw"] = e2_raw
    for (lag, budget, seed), frame in e2_raw.groupby(["release_lag_minutes", "budget_fraction", "seed"], sort=True):
        for variant in HIST_E2:
            values = score(frame.y_true, frame[variant])
            metrics_rows.append(_row("E2_raw", "historical_single_time_split", "performance_audit/historical_e2_test_predictions.csv.gz", variant, values, release_lag_minutes=int(lag), budget_fraction=float(budget), seed=int(seed), split="test"))
        if budget == .05 and seed == 42:
            samples.extend(_sample(frame, "E2", "historical_budget_5pct_seed_42", "phase2_replay", {variant: variant for variant in HIST_E2}, extra={"scenario": "budget_5pct"}))

    transfer = pd.read_csv(v2 / "agentic_transfer_predictions.csv.gz", parse_dates=["target_time", "origin_time"])
    data["transfer"] = transfer
    for lag in sorted(transfer.release_lag_minutes.unique()):
        for budget in sorted(transfer.budget_fraction.unique()):
            frame = transfer[(transfer.release_lag_minutes == lag) & (transfer.budget_fraction == budget)]
            for variant in TRANSFER_PRIMARY:
                if variant not in frame: continue
                values = score(frame.y_true, frame[variant]); ci = bootstrap_rmse(frame, variant) if values["n"] else {}
                metrics_rows.append(_row("v2_transfer", "rolling_3_folds_3_seeds", "agentic_v2/agentic_transfer_predictions.csv.gz", variant, {**values, "ci_low": ci.get("ci_low"), "ci_high": ci.get("ci_high"), "n_blocks": ci.get("n_blocks")}, release_lag_minutes=int(lag), budget_fraction=float(budget), split="test"))
                hold = frame[frame.fold == 2]
                hold_values = score(hold.y_true, hold[variant]); hold_ci = bootstrap_rmse(hold, variant) if hold_values["n"] else {}
                metrics_rows.append(_row("v2_transfer_holdout", "fold_2_only", "agentic_v2/agentic_transfer_predictions.csv.gz", variant, {**hold_values, "ci_low": hold_ci.get("ci_low"), "ci_high": hold_ci.get("ci_high"), "n_blocks": hold_ci.get("n_blocks")}, release_lag_minutes=int(lag), budget_fraction=float(budget), fold=2, split="test"))
    for lag in (0, 120):
        rep = transfer[(transfer.release_lag_minutes == lag) & (transfer.fold == 2) & (transfer.budget_fraction == .05) & (transfer.seed == 42)]
        samples.extend(_sample(rep, "v2_transfer", "fold_2_budget_5pct_seed_42", "agentic_v2", {key: key for key in ("A0_optimized", "A3_direct", "T0_from_scratch", "T2_fine_tune")}, extra={"scenario": "budget_5pct"}))

    missing = pd.read_csv(v2 / "agentic_missing_predictions.csv.gz", parse_dates=["target_time", "origin_time"])
    data["missing"] = missing
    for lag in sorted(missing.release_lag_minutes.unique()):
        for mechanism in sorted(missing.mechanism.unique()):
            for ratio in sorted(missing.ratio.unique()):
                frame = missing[(missing.release_lag_minutes == lag) & (missing.mechanism == mechanism) & (missing.ratio == ratio)]
                for variant in MISSING_PRIMARY:
                    if variant not in frame: continue
                    values = score(frame.y_true, frame[variant])
                    metrics_rows.append(_row("v2_missing", "rolling_3_folds_3_seeds", "agentic_v2/agentic_missing_predictions.csv.gz", variant, values, release_lag_minutes=int(lag), mechanism=mechanism, ratio=float(ratio), split="test"))
                    hold = frame[frame.fold == 2]; hold_values = score(hold.y_true, hold[variant])
                    metrics_rows.append(_row("v2_missing_holdout", "fold_2_only", "agentic_v2/agentic_missing_predictions.csv.gz", variant, hold_values, release_lag_minutes=int(lag), mechanism=mechanism, ratio=float(ratio), fold=2, split="test"))
    for lag in (0, 120):
        rep = missing[(missing.release_lag_minutes == lag) & (missing.fold == 2) & (missing.mechanism == "mcar") & (missing.ratio == .3) & (missing.seed == 42)]
        samples.extend(_sample(rep, "v2_missing", "fold_2_mcar_30pct_seed_42", "agentic_v2", {key: key for key in ("A0_optimized", "M2_knn", "M3_mice", "M1_median")}, extra={"scenario": "mcar_30pct"}))

    focused = _read_json(v2 / "agentic_real_focused_results.json")
    data["focused"] = focused
    for component, raw, keys, comparisons in (("transfer", transfer, ["release_lag_minutes", "budget_fraction"], ("A3_direct", "T0_from_scratch", "legacy_A0")), ("missingness", missing, ["release_lag_minutes", "mechanism", "ratio"], ("M2_knn", "M3_mice", "legacy_A0"))):
        for condition, frame in raw[raw.fold == 2].groupby(keys, sort=True):
            condition = condition if isinstance(condition, tuple) else (condition,)
            meta = dict(zip(keys, condition))
            for baseline in comparisons:
                if baseline not in frame or not frame[baseline].notna().any(): continue
                stat = bootstrap_rmse(frame, "A0_optimized", baseline)
                audits.append({"component": component, "scope": "holdout_fold_2", "variant": "A0_optimized", "baseline": baseline, **meta, **stat})
    audits = holm_adjust(audits, ["component", "release_lag_minutes", "budget_fraction", "mechanism", "ratio"])
    data["holdout_statistics"] = audits

    e3 = _read_json(root / "phase3" / "e3_results.json")
    data["e3"] = e3
    for row in e3["summary"]:
        if row["split"] != "test": continue
        metrics_rows.append(_row("E3_summary", "historical_single_time_split", "phase3/e3_results.json", row["method"], {"rmse": row.get("all_rmse_mean"), "accepted_rmse": row.get("accepted_rmse_mean"), "effective_rmse": row.get("effective_rmse_mean"), "availability": row.get("availability_mean"), "coverage": row.get("interval_coverage_mean"), "unsafe_rate": row.get("unsafe_accept_rate_mean"), "selection_error": row.get("selection_error_rate_mean")}, release_lag_minutes=row["release_lag_minutes"], mechanism=row["mechanism"], ratio=row["ratio"], split="test"))
    e3_representative = []; e3_tie = {"finite_pairs": 0, "max_abs_difference": 0.0, "different_pairs": 0}
    representative_ids = {"mcar_r0.30_s42", "continuous_r0.30_w48h_s42", "structural_r0.30_mixed_s42", "importance_r0.30_high_s42", "joint_r0.30_w48h_s42"}
    for chunk in pd.read_csv(root / "phase3" / "e3_test_predictions.csv.gz", chunksize=50000, parse_dates=["target_time"], low_memory=False):
        take = chunk.m7.notna() & chunk.m2.notna(); diff = (chunk.loc[take, "m7"] - chunk.loc[take, "m2"]).abs().to_numpy()
        if len(diff): e3_tie["finite_pairs"] += len(diff); e3_tie["max_abs_difference"] = max(e3_tie["max_abs_difference"], float(diff.max())); e3_tie["different_pairs"] += int((diff > 1e-8).sum())
        selected = chunk[chunk.scenario_id.isin(representative_ids)]
        if not selected.empty: e3_representative.append(selected)
    e3_rep = pd.concat(e3_representative, ignore_index=True); data["e3_representative"] = e3_rep; data["e3_tie"] = e3_tie
    for (lag, scenario), frame in e3_rep.groupby(["release_lag_minutes", "scenario_id"], sort=True):
        for col, variant in HIST_E3.items():
            metrics_rows.append(_row("E3", "historical_representative_seed_42", "phase3/e3_test_predictions.csv.gz", variant, score(frame.y_true, frame[col]), release_lag_minutes=int(lag), scenario=scenario, split="test"))
    for lag in (0, 120):
        frame = e3_rep[(e3_rep.release_lag_minutes == lag) & (e3_rep.scenario_id == "mcar_r0.30_s42")]
        samples.extend(_sample(frame, "E3", "historical_mcar_30pct_seed_42", "phase3", {"m2": "M2_knn", "m3": "M3_mice", "m7": "M7_agent"}, extra={"scenario": "mcar_30pct"}))

    e4 = _read_json(root / "phase4" / "e4_results.json"); data["e4"] = e4
    e4_raw = pd.read_csv(root / "phase4" / "e4_diagnosis_predictions.csv.gz", parse_dates=["target_time", "origin_time"]); data["e4_raw"] = e4_raw
    for row in e4["diagnosis_summary"]:
        if row["split"] != "test": continue
        metrics_rows.append(_row("E4_diagnosis", "controlled_heldout_real_rows", "phase4/e4_results.json", row["method"], {"f1": row.get("f1_mean"), "precision": row.get("precision_mean"), "recall": row.get("recall_mean"), "false_positive_rate": row.get("false_positive_rate_mean"), "type_accuracy": row.get("type_accuracy_on_anomaly_mean"), "event_detection_rate": row.get("event_detection_rate_mean")}, release_lag_minutes=row["release_lag_minutes"], split="test"))
    for row in e4["uncertainty_summary"]:
        if row["split"] != "test": continue
        metrics_rows.append(_row("E4_uncertainty", "controlled_heldout_real_rows", "phase4/e4_results.json", row["method"], {"rmse": row.get("rmse_mean"), "coverage": row.get("coverage_mean"), "brier": row.get("brier_mean"), "ece": row.get("ece_mean"), "interval_width": row.get("mean_width_mean")}, release_lag_minutes=row["release_lag_minutes"], scenario=row["scenario"], split="test"))
    for lag in (0, 120):
        frame = e4_raw[(e4_raw.release_lag_minutes == lag) & (e4_raw.split == "test") & (e4_raw.seed == 42)].copy(); frame["predicted_class"] = frame.D3_agent_verified
        samples.extend(_sample(frame, "E4", "controlled_diagnosis_seed_42", "phase4", {"base_prediction": "base_ridge"}, extra={"scenario": "controlled_diagnosis"}))

    e5 = _read_json(root / "phase5" / "e5_results.json"); data["e5"] = e5
    e5_raw = pd.read_csv(root / "phase5" / "e5_predictions.csv.gz", parse_dates=["target_time", "origin_time"]); data["e5_raw"] = e5_raw
    for row in e5["summary"]:
        metrics_rows.append(_row("E5", "historical_single_time_split", "phase5/e5_results.json", row["strategy"], {"rmse": row.get("test_rmse_mean"), "mae": row.get("test_mae_mean"), "r2": row.get("test_r2_mean"), "unsafe_rate": row.get("unsafe_rate_mean"), "coverage": row.get("interval_coverage_mean"), "wrong_update_rate": row.get("wrong_update_rate_pooled")}, release_lag_minutes=row["release_lag_minutes"], scenario=row["scenario"], split="test"))
    for lag in (0, 120):
        frame = e5_raw[(e5_raw.release_lag_minutes == lag) & (e5_raw.scenario == "stress") & (e5_raw.seed == 42)]
        for strategy in ("S0_static", "S3_online", "S5_gated"):
            samples.extend(_sample(frame[frame.strategy == strategy], "E5", "historical_stress_seed_42", "phase5", {"prediction": strategy}, extra={"scenario": "stress"}))

    e6 = _read_json(root / "phase6" / "e6_results.json"); data["e6"] = e6
    for row in e6["lifecycle_summary"]:
        metrics_rows.append(_row("E6_lifecycle", "historical_3_folds", "phase6/e6_results.json", row["variant"], {"rmse": row.get("rmse_mean"), "mae": row.get("mae_mean"), "unsafe_rate": row.get("unsafe_rate_mean"), "coverage": row.get("interval_coverage_mean"), "wrong_update_rate": row.get("wrong_update_rate_mean"), "rollback_success": row.get("rollback_success_rate_mean")}, release_lag_minutes=row["release_lag_minutes"], scenario=row["scenario"], split="test"))
    e6_samples = []
    for chunk in pd.read_csv(root / "phase6" / "e6_lifecycle_predictions.csv.gz", chunksize=50000, parse_dates=["target_time", "origin_time"]):
        take = (chunk.fold == 2) & (chunk.scenario == "stress") & (chunk.seed == 42) & chunk.variant.isin(["A0_full", "S0_static", "S3_online", "S4_shadow"])
        if take.any(): e6_samples.append(chunk[take])
    e6_rep = pd.concat(e6_samples, ignore_index=True); data["e6_representative"] = e6_rep
    for (lag, variant), frame in e6_rep.groupby(["release_lag_minutes", "variant"], sort=True):
        metrics_rows.append(_row("E6_lifecycle_raw", "fold_2_stress_seed_42", "phase6/e6_lifecycle_predictions.csv.gz", variant, score(frame.y_true, frame.prediction), release_lag_minutes=int(lag), scenario="stress", fold=2, seed=42, split="test"))
        samples.extend(_sample(frame, "E6", "fold_2_stress_seed_42", "phase6", {"prediction": variant}, extra={"scenario": "stress"}))

    replay = pd.read_csv(v2 / "p3_real_predictions.csv.gz", parse_dates=["target_time", "origin_time"]); data["replay"] = replay
    replay_json = _read_json(v2 / "agentic_real_replay_results.json"); data["replay_json"] = replay_json
    for (lag, scenario, seed), frame in replay.groupby(["release_lag_minutes", "scenario", "seed"], sort=True):
        for column, variant in (("stable_prediction", "stable"), ("final_prediction", "final"), ("candidate_prediction", "candidate_counterfactual")):
            if column not in frame: continue
            values = score(frame.y_true, frame[column]); ci = bootstrap_rmse(frame, variant=column) if values["n"] else {}
            if column == "final_prediction" and "interval_lower" in frame:
                finite = np.isfinite(frame.final_prediction) & np.isfinite(frame.interval_lower) & np.isfinite(frame.interval_upper)
                values["coverage"] = float(((frame.y_true[finite] >= frame.interval_lower[finite]) & (frame.y_true[finite] <= frame.interval_upper[finite])).mean()) if finite.any() else None
            runtime = next((item.get("shadow", {}).get("runtime") for item in replay_json["rows"] if item["release_lag_minutes"] == lag and item["scenario"] == scenario and item["seed"] == seed), None) if variant == "candidate_counterfactual" else None
            runtime_metrics = {"wall_p95_ms_per_row": runtime.get("candidate_inference_ms_per_row"), "cpu_p95_ms_per_row": runtime.get("candidate_cpu_ms_per_row"), "process_rss_mb": runtime.get("process_rss_mb"), "runtime_scope": runtime.get("scope")} if runtime else {}
            metrics_rows.append(_row("v2_replay", "single_asset_four_way_split", "agentic_v2/p3_real_predictions.csv.gz", variant, {**values, **runtime_metrics, "ci_low": ci.get("ci_low"), "ci_high": ci.get("ci_high"), "n_blocks": ci.get("n_blocks")}, release_lag_minutes=int(lag), scenario=scenario, seed=int(seed), split="test"))
        if scenario == "controlled_recoverable_shift" and seed == 42:
            samples.extend(_sample(frame, "v2_replay", "controlled_recoverable_shift_seed_42", "agentic_v2", {"stable_prediction": "stable", "final_prediction": "final", "candidate_prediction": "candidate_counterfactual"}))
        elif scenario == "clean" and seed == 42:
            samples.extend(_sample(frame, "v2_replay", "clean_seed_42", "agentic_v2", {"stable_prediction": "stable", "final_prediction": "final"}))

    e1 = _read_json(v2 / "e1" / "e1_results.json"); data["e1"] = e1
    for row in e1["summary"]:
        metrics_rows.append(_row("E1", "independent_10_task_reference", "agentic_v2/e1/e1_results.json", row["method"], {"exact_set_match": row.get("exact_set_match"), "f1": row.get("f1"), "incompatible_rejection": row.get("incompatible_rejection_rate")}, split="benchmark"))
    synthetic = _read_json(v2 / "agentic_synthetic_results.json"); data["synthetic"] = synthetic
    for row in synthetic["summary"]:
        metrics_rows.append(_row("v2_synthetic", "synthetic_contract_only", "agentic_v2/agentic_synthetic_results.json", row["variant"], {"task_success": row.get("task_success_rate"), "unsafe_rate": row.get("unsafe_action_rate"), "availability": row.get("prediction_available_rate"), "tool_calls": row.get("mean_tool_calls")}, split=row["split"]))

    data["metrics"] = pd.DataFrame(metrics_rows); data["samples"] = pd.concat(samples, ignore_index=True)
    return data


def write_performance(project: Path, output: Path, data: dict[str, Any]) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    data["metrics"].to_csv(output / "performance_metrics.csv", index=False)
    data["samples"].to_csv(output / "observed_vs_predicted.csv.gz", index=False, compression="gzip", float_format="%.12g")
    pd.DataFrame(data["holdout_statistics"]).to_csv(output / "holdout_statistics.csv", index=False)
    data["e2_raw"].to_csv(output / "historical_e2_test_predictions.csv.gz", index=False, compression="gzip", float_format="%.12g")
    data["e3_representative"].to_csv(output / "historical_e3_representative.csv.gz", index=False, compression="gzip", float_format="%.12g")
    data["e6_representative"].to_csv(output / "historical_e6_representative.csv.gz", index=False, compression="gzip", float_format="%.12g")
    checks = []
    checked = unavailable = alias_mismatches = 0; max_diff = 0.0
    for row in data["e2"]["rows"]:
        frame = data["e2_raw"][(data["e2_raw"].release_lag_minutes == row["release_lag_minutes"]) & (data["e2_raw"].budget_fraction == row["budget_fraction"]) & (data["e2_raw"].seed == row["seed"])]
        if frame.empty: raise ValueError("Historical E2 prediction condition missing")
        variant = row["strategy"]
        if not row["available"]:
            if frame[variant].notna().any(): raise ValueError(f"Historical E2 unavailable strategy has outputs: {variant}")
            unavailable += 1; continue
        measured = score(frame.y_true, frame[variant])["rmse"]
        if measured is None: raise ValueError(f"Historical E2 available strategy has no outputs: {variant}")
        max_diff = max(max_diff, abs(measured - row["test"]["rmse"])); checked += 1
        if "selected_strategy" in row:
            alias_mismatches += int((frame[variant] != frame[row["selected_strategy"]]).sum())
    checks.append({"component": "historical_E2", "checked_runs": checked, "max_abs_rmse_difference": max_diff, "unavailable_runs": unavailable, "alias_mismatches": alias_mismatches, "passed": checked == sum(row["available"] for row in data["e2"]["rows"]) and unavailable == sum(not row["available"] for row in data["e2"]["rows"]) and alias_mismatches == 0 and max_diff < 1e-8})
    for component, raw, rows in (("transfer", data["transfer"], data["focused"]["transfer_rows"]), ("missing", data["missing"], data["focused"]["missing_rows"])):
        lookup = {(row["release_lag_minutes"], row["fold"], row.get("budget_fraction"), row.get("scenario_id"), row["seed"], row["variant"]): row for row in rows if row.get("rmse") is not None}
        keys = ["release_lag_minutes", "fold", "budget_fraction", "seed"] if component == "transfer" else ["release_lag_minutes", "fold", "scenario_id", "seed"]
        variants = TRANSFER_PRIMARY if component == "transfer" else MISSING_PRIMARY
        checked = 0; max_diff = 0.0
        for condition, frame in raw.groupby(keys, sort=True):
            meta = dict(zip(keys, condition))
            for variant in variants:
                if variant not in frame: continue
                row = lookup.get((meta["release_lag_minutes"], meta["fold"], meta.get("budget_fraction"), meta.get("scenario_id"), meta["seed"], variant))
                if row is None: continue
                computed = score(frame.y_true, frame[variant])["rmse"]
                if computed is not None:
                    checked += 1; max_diff = max(max_diff, abs(computed - row["rmse"]))
        checks.append({"component": component, "checked_runs": checked, "max_abs_rmse_difference": max_diff, "passed": max_diff < 1e-8})
    checks.append({"component": "historical_E3_M7_vs_M2_finite_pairs", **data["e3_tie"], "passed": data["e3_tie"]["different_pairs"] == 0})
    runtime_rows = []
    thresholds = data["replay_json"].get("workflow", {}).get("admission_runtime", {})
    for row in data["replay_json"]["rows"]:
        runtime = (row.get("shadow") or {}).get("runtime") or {}
        wall = runtime.get("candidate_inference_ms_per_row"); cpu = runtime.get("candidate_cpu_ms_per_row"); rss = runtime.get("process_rss_mb")
        passed = bool(thresholds.get("enabled") and wall is not None and cpu is not None and rss is not None and np.isfinite(wall) and np.isfinite(cpu) and np.isfinite(rss) and wall <= thresholds["max_candidate_inference_ms_per_row"] and cpu <= thresholds["max_candidate_cpu_ms_per_row"] and rss <= thresholds["max_process_rss_mb"])
        runtime_rows.append({"release_lag_minutes": row["release_lag_minutes"], "scenario": row["scenario"], "seed": row["seed"], "wall_p95_ms_per_row": wall, "cpu_p95_ms_per_row": cpu, "process_rss_mb": rss, "passed": passed})
    pd.DataFrame(runtime_rows).to_csv(output / "runtime_audit.csv", index=False)
    checks.append({"component": "v2_runtime_gate", "checked_runs": len(runtime_rows), "passed": bool(runtime_rows) and all(row["passed"] for row in runtime_rows), "max_wall_p95_ms_per_row": max((row["wall_p95_ms_per_row"] for row in runtime_rows if row["wall_p95_ms_per_row"] is not None), default=None), "max_cpu_p95_ms_per_row": max((row["cpu_p95_ms_per_row"] for row in runtime_rows if row["cpu_p95_ms_per_row"] is not None), default=None), "max_process_rss_mb": max((row["process_rss_mb"] for row in runtime_rows if row["process_rss_mb"] is not None), default=None)})
    pd.DataFrame(checks).to_csv(output / "prediction_audit.csv", index=False)
    result = {"run_id": utc_now(), "phase": "agentic_v2_performance_audit", "source_hashes": source_hashes(project), "environment": environment(), "data_sha256": data["focused"]["data_sha256"], "checks": checks, "holdout_statistics": len(data["holdout_statistics"]), "metric_rows": len(data["metrics"]), "sample_rows": len(data["samples"]), "evidence_boundaries": ["Mendeley single asset only; not cross-device or cross-process", "Controlled missingness/drift are interventions, not observed industrial failures", "0 and 120 minute label lags are assumptions", "E3 M7 finite outputs equal KNN; rejection is separate", "Synthetic A0-A9 success is a contract/action metric, not industrial prediction performance"], "artifacts": {"metrics": str(output / "performance_metrics.csv"), "samples": str(output / "observed_vs_predicted.csv.gz"), "holdout_statistics": str(output / "holdout_statistics.csv"), "prediction_audit": str(output / "prediction_audit.csv"), "runtime_audit": str(output / "runtime_audit.csv"), "historical_e2": str(output / "historical_e2_test_predictions.csv.gz")}}
    write_json(output / "performance_summary.json", result)
    return result
