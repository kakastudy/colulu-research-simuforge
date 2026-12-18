import time
from typing import Any

import numpy as np

from ..evaluation.metrics import metrics
from ..models.baselines import build_model, predict_flat
from ..registry import Registry
from .statistics import block_errors


def regimes(train, test, features: list[str], quantiles: list[float]) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    if len(quantiles) != 2 or not 0 < quantiles[0] < quantiles[1] < 1:
        raise ValueError("Regime quantiles must be two increasing values in (0,1)")
    masks = {"all": np.ones(len(test), dtype=bool)}; thresholds = {}
    for feature in features:
        if feature not in train or feature not in test:
            raise ValueError(f"Unknown regime feature: {feature}")
        low, high = np.quantile(train[feature].to_numpy(dtype=float), quantiles)
        values = test[feature].to_numpy(dtype=float)
        masks[f"{feature}:low"] = values <= low
        masks[f"{feature}:mid"] = (values > low) & (values < high)
        masks[f"{feature}:high"] = values >= high
        thresholds[feature] = {"low": float(low), "high": float(high), "quantiles": quantiles}
    return masks, thresholds


def run_models(fold: dict[str, Any], feature_names: list[str], cfg: dict[str, Any], lag: int, registry: Registry) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    train, test = fold["train"], fold["test"]
    masks, thresholds = regimes(train, test, cfg["regime_features"], cfg["regime_quantiles"])
    rows = []; blocks = []; efficiency = []; predictions = {}
    for model_id in cfg["model_families"]:
        manifest = registry.model(model_id)
        if model_id == "random_forest":
            manifest = {**manifest, "parameters": {**manifest["parameters"], "n_jobs": cfg.get("random_forest_n_jobs", 1)}}
        model = build_model(model_id, manifest, seed=cfg["seeds"][0])
        start = time.perf_counter(); model.fit(train[feature_names], train.target.to_numpy()); fit_seconds = time.perf_counter() - start
        start = time.perf_counter(); pred = predict_flat(model, test[feature_names]); prediction_seconds = time.perf_counter() - start
        if not np.isfinite(pred).all():
            raise ValueError(f"Nonfinite E6 model prediction: {model_id}")
        predictions[model_id] = pred
        for key, mask in masks.items():
            if not mask.any():
                continue
            axis, regime = ("all", "all") if key == "all" else key.split(":", 1)
            y = test.target.to_numpy()[mask]; values = pred[mask]
            rows.append({"release_lag_minutes": lag, "fold": fold["fold"], "model": model_id, "axis": axis, "regime": regime, **metrics(y, values), "unsafe_rate": float((np.abs(y - values) > .25).mean()), "fit_seconds": fit_seconds, "prediction_seconds": prediction_seconds, "mean_inference_ms_per_row": prediction_seconds * 1000 / len(test)})
        efficiency.append({"component": "model_family", "release_lag_minutes": lag, "fold": fold["fold"], "model": model_id, "fit_seconds": fit_seconds, "prediction_seconds": prediction_seconds, "mean_inference_ms_per_row": prediction_seconds * 1000 / len(test), "tool_calls": 2})
    for item in block_errors(test.target_time, test.target.to_numpy(), predictions, cfg["block_days"]):
        blocks.append({"release_lag_minutes": lag, "fold": fold["fold"], **item})
    return rows, blocks, efficiency, thresholds
