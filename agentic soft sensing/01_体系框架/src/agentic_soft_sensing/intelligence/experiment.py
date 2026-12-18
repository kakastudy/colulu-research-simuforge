import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..adaptation.missingness import process_groups
from ..adaptation.strategies import fit_ridge, predict
from ..config import load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..data.splits import chronological_split
from ..evaluation.metrics import metrics
from ..provenance import sha256, write_json
from ..registry import Registry
from .diagnosis import causal_residual_signal, diagnose, diagnosis_metrics, fit_diagnosis_stats, inject_events, input_signals
from .features import feature_intelligence
from .operators import operator_benchmark
from .uncertainty import calibrate_uncertainty, ensemble_predictions, evaluate_uncertainty, fit_expanding_ensemble, uncertainty_state


DIAGNOSIS_METHODS = ["D0_none", "D1_zscore", "D2_rules", "D3_agent_verified"]


def _summary(rows: list[dict[str, Any]], keys: list[str], fields: list[str]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[tuple(row[key] for key in keys)].append(row)
    result = []
    for key, items in sorted(grouped.items()):
        item = dict(zip(keys, key)); item["n_runs"] = len(items)
        for field in fields:
            values = [row[field] for row in items if row.get(field) is not None]
            item[field + "_mean"] = float(np.mean(values)) if values else None
            item[field + "_std"] = float(np.std(values)) if values else None
        result.append(item)
    return result


def run_e4(data_root: Path, output_dir: Path, trace=None, llm_client=None) -> dict[str, Any]:
    started = time.perf_counter()
    cfg = load_yaml("phase4.yaml")["phase4"]
    forecast = project_config()["forecast"]
    split_cfg = project_config()["split"]
    bundle = load_mendeley(data_root)
    feature_results = {}
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame["target_time"]) for item in feature_results.values()))
    feature_results_all = {}
    diagnosis_detail = []
    diagnosis_events = []
    diagnosis_predictions = []
    uncertainty_detail = []
    uncertainty_calibration = {}
    splits = {}
    residual_thresholds = {}
    for lag in cfg["release_lags_minutes"]:
        if trace:
            trace.event("e4_lag", "started", release_lag_minutes=lag)
        features = feature_results[lag]
        frame = features.frame[features.frame["target_time"].isin(common)].copy().reset_index(drop=True)
        split = chronological_split(frame, train_fraction=split_cfg["train_fraction"], validation_fraction=split_cfg["validation_fraction"], test_fraction=split_cfg["test_fraction"], purge_minutes=split_cfg["purge_minutes"])
        train = split.frame[split.frame.split == "train"].reset_index(drop=True)
        validation = split.frame[split.frame.split == "validation"].reset_index(drop=True)
        test = split.frame[split.frame.split == "test"].reset_index(drop=True)
        splits[str(lag)] = split.summary
        groups = process_groups(features.feature_names)
        fi = feature_intelligence(train, validation, test, features.feature_names, groups, cfg)
        feature_results_all[str(lag)] = fi
        base = fit_ridge(train[features.feature_names], train.target.to_numpy(), cfg["ridge_alpha"])
        ensemble = fit_expanding_ensemble(train, features.feature_names, cfg)
        clean_val_pred = predict(base, validation[features.feature_names])
        clean_val_residual = causal_residual_signal(validation, clean_val_pred, validation.target.to_numpy(), lag, cfg)
        threshold = max(float(np.quantile(np.abs(clean_val_residual), .99)) * cfg["diagnosis_residual_threshold_multiplier"], 0.05)
        residual_thresholds[str(lag)] = threshold
        stats = fit_diagnosis_stats(train, groups, threshold, fi["full_order"][:cfg["feature_top_k"]], residual_baseline=float(np.median(clean_val_residual)))
        train_label_std = max(float(train.last_si.std()), 1e-9)
        event_threshold = float(np.quantile(validation.target.to_numpy(), cfg["uncertainty_event_quantile"]))
        records = {"validation": [], "test": []}
        for split_name, frame_split in (("validation", validation), ("test", test)):
            clean_X = frame_split[features.feature_names].reset_index(drop=True)
            clean_pred = predict(base, clean_X)
            clean_ensemble_mean, clean_ensemble_std = ensemble_predictions(ensemble, clean_X)
            clean_signals = input_signals(clean_X, groups, stats, cfg)
            records[split_name].append({"scenario": "clean", "seed": None, "split": split_name, "y": frame_split.target.to_numpy(), "base_pred": clean_pred, "ensemble_mean": clean_ensemble_mean, "ensemble_std": clean_ensemble_std, "state": uncertainty_state(clean_X, clean_signals["max_z"], train_label_std)})
            for seed in cfg["seeds"]:
                injected = inject_events(frame_split, features.feature_names, groups, fi["full_order"], stats, cfg, seed, 1 if split_name == "validation" else 2)
                X = injected["X"]; y = injected["y"]
                pred = predict(base, X)
                signals = input_signals(X, groups, stats, cfg)
                residual = causal_residual_signal(frame_split, pred, y, lag, cfg)
                predictions = {}
                for method in DIAGNOSIS_METHODS:
                    predicted, evidence = diagnose(signals, residual, stats, cfg, method)
                    item = diagnosis_metrics(injected["truth"], predicted, injected["event_ids"], injected["events"], pre_window=cfg["diagnosis_window_rows"])
                    detail = {"release_lag_minutes": lag, "split": split_name, "seed": seed, "method": method, **{key: value for key, value in item.items() if key != "events"}}
                    diagnosis_detail.append(detail)
                    for event in item["events"]:
                        diagnosis_events.append({"release_lag_minutes": lag, "split": split_name, "seed": seed, "method": method, **event})
                    predictions[method] = predicted
                    if method == "D3_agent_verified":
                        predictions["D3_evidence"] = evidence
                pred_frame = pd.DataFrame({"release_lag_minutes": lag, "split": split_name, "seed": seed, "target_time": frame_split.target_time, "origin_time": frame_split.origin_time, "truth": injected["truth"], "event_id": injected["event_ids"], "max_z": signals["max_z"], "count_z2": signals["count_z2"], "count_z3": signals["count_z3"], "stuck": signals["stuck"], "residual_ewma": residual, "y_true": y, "base_prediction": pred, **predictions})
                diagnosis_predictions.append(pred_frame)
                ensemble_mean, ensemble_std = ensemble_predictions(ensemble, X)
                records[split_name].append({"scenario": "stress", "seed": seed, "split": split_name, "y": y, "base_pred": pred, "ensemble_mean": ensemble_mean, "ensemble_std": ensemble_std, "state": uncertainty_state(X, signals["max_z"], train_label_std)})
        calibration = calibrate_uncertainty(records["validation"], cfg)
        uncertainty_calibration[str(lag)] = {**calibration, "event_threshold": event_threshold}
        for split_name in ("validation", "test"):
            for record in records[split_name]:
                for row in evaluate_uncertainty(record, calibration, event_threshold, cfg):
                    row["release_lag_minutes"] = lag
                    uncertainty_detail.append(row)
        if trace:
            trace.event("e4_lag", "completed", release_lag_minutes=lag, residual_threshold=threshold, feature_stability=fi["mean_spearman"])
    diagnosis_summary = _summary(diagnosis_detail, ["release_lag_minutes", "split", "method"], ["precision", "recall", "f1", "false_positive_rate", "false_negative_rate", "type_accuracy_on_anomaly", "event_detection_rate", "correct_type_event_rate", "mean_detection_delay_rows", "mean_correct_type_delay_rows"])
    uncertainty_summary = _summary(uncertainty_detail, ["release_lag_minutes", "split", "scenario", "method"], ["rmse", "coverage", "overconfidence", "mean_width", "brier", "ece", "event_rate"])
    registry = Registry()
    operators = operator_benchmark(registry, llm_client)
    llm = operators["llm"]["status"]
    elapsed = time.perf_counter() - started
    result = {"phase": "phase4_intelligence", "experiment": "E4", "config": cfg, "common_target_rows": len(common), "splits": splits, "feature_intelligence": feature_results_all, "diagnosis_detail": diagnosis_detail, "diagnosis_summary": diagnosis_summary, "diagnosis_events": diagnosis_events, "uncertainty_detail": uncertainty_detail, "uncertainty_summary": uncertainty_summary, "uncertainty_calibration": uncertainty_calibration, "residual_thresholds": residual_thresholds, "operators": operators, "llm": llm, "elapsed_seconds": elapsed, "data_sha256": sha256(bundle.raw_files["first"]), "notes": ["Diagnosis anomalies are controlled interventions on held-out real-data rows, not observed industrial failures.", "Residual diagnosis is causal: only labels released before each forecast origin are used.", "D3 is a deterministic verified Agent, not an LLM; optional LLM comparison is not run without an injected client.", "Uncertainty calibration uses validation clean and controlled-stress rows only; test labels are not used for thresholds."]}
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "e4_results.json", result)
    pd.DataFrame(diagnosis_detail).to_csv(output_dir / "e4_diagnosis_detail.csv", index=False)
    pd.DataFrame(diagnosis_summary).to_csv(output_dir / "e4_diagnosis_summary.csv", index=False)
    pd.DataFrame(diagnosis_events).to_csv(output_dir / "e4_diagnosis_events.csv", index=False)
    pd.DataFrame(uncertainty_detail).to_csv(output_dir / "e4_uncertainty_detail.csv", index=False)
    pd.DataFrame(uncertainty_summary).to_csv(output_dir / "e4_uncertainty_summary.csv", index=False)
    pd.DataFrame(operators["rows"]).to_csv(output_dir / "e4_operator_results.csv", index=False)
    pd.DataFrame(operators["summary"]).to_csv(output_dir / "e4_operator_summary.csv", index=False)
    if operators["llm"]["literal_comparison"]:
        pd.DataFrame(operators["llm"]["literal_comparison"]).to_csv(output_dir / "e4_llm_operator_results.csv", index=False)
    stability_rows = []
    downstream_rows = []
    for lag, item in feature_results_all.items():
        for group, stats in item["stability"].items():
            stability_rows.append({"release_lag_minutes": int(lag), "group": group, **stats})
        for row in item["downstream"]:
            downstream_rows.append({"release_lag_minutes": int(lag), "selection": row["selection"], "groups": ",".join(row["groups"]), "feature_count": row["feature_count"], "validation_rmse": row["validation"]["rmse"], "test_rmse": row["test"]["rmse"]})
    pd.DataFrame(stability_rows).to_csv(output_dir / "e4_feature_stability.csv", index=False)
    pd.DataFrame(downstream_rows).to_csv(output_dir / "e4_feature_downstream.csv", index=False)
    pd.concat(diagnosis_predictions, ignore_index=True).to_csv(output_dir / "e4_diagnosis_predictions.csv.gz", index=False, compression="gzip", float_format="%.8f")
    return result
