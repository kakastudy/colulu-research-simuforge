import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ..config import project_config
from ..contracts import TaskSpec
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..data.splits import chronological_split
from ..lifecycle.gate import OutputGate
from ..models.baselines import build_model, predict_flat
from ..provenance import sha256, stable_json, write_json
from ..registry import Registry
from .metrics import block_bootstrap_rmse, metrics, monthly_metrics


def run_baseline(data_root: Path, output_dir: Path, artifact_dir: Path, release_lags: list[int] | None = None, model_ids: list[str] | None = None, seed: int = 42, trace=None) -> dict[str, Any]:
    config = project_config()
    forecast = config["forecast"]
    split_cfg = config["split"]
    baseline_cfg = config["baseline"]
    release_lags = release_lags if release_lags is not None else forecast["label_release_lag_minutes"]
    model_ids = model_ids if model_ids is not None else baseline_cfg["models"]
    registry = Registry()
    bundle = load_mendeley(data_root)
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    predictions: list[pd.DataFrame] = []
    split_summaries: dict[str, Any] = {}
    feature_summaries: dict[str, Any] = {}
    feature_results = {}
    for lag in release_lags:
        if trace:
            trace.event("features", "started", release_lag_minutes=lag)
        feature_result = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
        feature_results[lag] = feature_result
        if trace:
            trace.event("features", "completed", release_lag_minutes=lag, rows=len(feature_result.frame), skipped=feature_result.skipped)
    common_targets = set.intersection(*(set(item.frame["target_time"]) for item in feature_results.values()))
    for lag in release_lags:
        feature_result = feature_results[lag]
        aligned = feature_result.frame[feature_result.frame["target_time"].isin(common_targets)].copy().reset_index(drop=True)
        split = chronological_split(aligned, train_fraction=split_cfg["train_fraction"], validation_fraction=split_cfg["validation_fraction"], test_fraction=split_cfg["test_fraction"], purge_minutes=split_cfg["purge_minutes"])
        frame = split.frame
        feature_summaries[str(lag)] = {"config": feature_result.config, "skipped": feature_result.skipped, "rows_before_alignment": len(feature_result.frame), "rows": len(frame), "alignment_dropped": len(feature_result.frame) - len(frame), "feature_count": len(feature_result.feature_names), "feature_names": feature_result.feature_names, "feature_units": feature_result.feature_units}
        split_summaries[str(lag)] = split.summary
        task = TaskSpec(task_id=f"phase1_baseline_lag_{lag}", dataset_id=bundle.dataset_id, target=forecast["target"], target_unit=forecast["target_unit"], horizon_minutes=forecast["horizon_minutes"], feature_set_id=forecast["feature_set"], available_features=tuple(feature_result.feature_names), feature_units=feature_result.feature_units, label_release_lag_minutes=lag, allow_deployment=False)
        for model_id in model_ids:
            manifest = registry.model(model_id)
            compatibility = registry.check(model_id, task)
            if not compatibility.compatible:
                raise ValueError(f"Model incompatible: {model_id}: {compatibility.reasons}")
            if trace:
                trace.event("model", "started", model_id=model_id, release_lag_minutes=lag)
            train = frame[frame["split"] == "train"]
            validation = frame[frame["split"] == "validation"]
            test = frame[frame["split"] == "test"]
            X_train = train[feature_result.feature_names]
            X_validation = validation[feature_result.feature_names]
            X_test = test[feature_result.feature_names]
            model = build_model(model_id, manifest, seed=seed)
            fit_start = time.perf_counter()
            model.fit(X_train, train["target"].to_numpy())
            fit_seconds = time.perf_counter() - fit_start
            predict_start = time.perf_counter()
            val_pred = predict_flat(model, X_validation)
            test_pred = predict_flat(model, X_test)
            predict_seconds = time.perf_counter() - predict_start
            gate_val = OutputGate.validate(val_pred, len(validation))
            gate_test = OutputGate.validate(test_pred, len(test))
            if not gate_val.accepted or not gate_test.accepted:
                raise ValueError(f"Output gate rejected {model_id}: {gate_val.reasons}; {gate_test.reasons}")
            val_metrics = metrics(validation["target"].to_numpy(), val_pred)
            test_metrics = metrics(test["target"].to_numpy(), test_pred)
            ci = block_bootstrap_rmse(test["target"].to_numpy(), test_pred, test["target_time"], block_days=baseline_cfg["block_days"], resamples=baseline_cfg["block_bootstrap_resamples"], seed=seed)
            result = {"model_id": model_id, "version": manifest["version"], "release_lag_minutes": lag, "validation": val_metrics, "test": test_metrics, "test_rmse_block_bootstrap": ci, "monthly_test": monthly_metrics(test, test["target"].to_numpy(), test_pred), "fit_seconds": fit_seconds, "predict_seconds": predict_seconds, "output_gate": {"validation": OutputGate.to_dict(gate_val), "test": OutputGate.to_dict(gate_test)}}
            results.append(result)
            predictions.append(pd.DataFrame({"release_lag_minutes": lag, "model_id": model_id, "target_time": test["target_time"].to_numpy(), "origin_time": test["origin_time"].to_numpy(), "y_true": test["target"].to_numpy(), "y_pred": test_pred, "last_si": test["last_si"].to_numpy(), "split": "test"}))
            artifact_path = artifact_dir / f"lag_{lag}" / f"{model_id}.joblib"
            artifact_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump({"model": model, "model_id": model_id, "version": manifest["version"], "feature_names": feature_result.feature_names, "release_lag_minutes": lag}, artifact_path)
            card = {"model_id": model_id, "version": manifest["version"], "manifest": manifest, "training_domain": {"dataset_id": bundle.dataset_id, "asset_id": bundle.metadata["asset_id"], "start": str(train["target_time"].min()), "end": str(train["target_time"].max()), "rows": len(train), "feature_set": forecast["feature_set"], "feature_hash": sha256_text(feature_result.feature_names)}, "applicability_domain": {"dataset_id": bundle.dataset_id, "target": forecast["target"], "target_unit": forecast["target_unit"], "horizon_minutes": forecast["horizon_minutes"], "release_lag_minutes": lag, "release_lag_is_assumption": True, "cross_device_validated": False, "missing_factor_validated": False, "online_deployment_allowed": False}, "evaluation_history": [result], "artifact": {"path": str(artifact_path), "sha256": sha256(artifact_path)}, "evidence": {"data_sha256": sha256(bundle.raw_files["first"]), "config_sha256": sha256_text(config), "seed": seed}}
            cards.append(card)
            if trace:
                trace.event("model", "completed", model_id=model_id, release_lag_minutes=lag, test_rmse=test_metrics["rmse"])
    result = {"phase": "phase1_foundation", "seed": seed, "release_lags": release_lags, "model_ids": model_ids, "common_target_rows": len(common_targets), "feature_summaries": feature_summaries, "splits": split_summaries, "results": results, "model_cards": cards}
    write_json(output_dir / "baseline_results.json", result)
    pd.DataFrame([{**{k: row[k] for k in ("model_id", "version", "release_lag_minutes", "fit_seconds", "predict_seconds")}, **{f"validation_{k}": v for k, v in row["validation"].items()}, **{f"test_{k}": v for k, v in row["test"].items()}, "test_rmse_ci_low": row["test_rmse_block_bootstrap"]["ci_low"], "test_rmse_ci_high": row["test_rmse_block_bootstrap"]["ci_high"]} for row in results]).to_csv(output_dir / "baseline_metrics.csv", index=False)
    if baseline_cfg["save_test_predictions"]:
        pd.concat(predictions, ignore_index=True).to_csv(output_dir / "test_predictions.csv", index=False)
    write_json(output_dir / "model_registry.json", {"static": registry.snapshot(), "trained_model_cards": cards})
    return result


def sha256_text(value: Any) -> str:
    import hashlib
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()
