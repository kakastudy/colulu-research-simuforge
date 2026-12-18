from typing import Any

import numpy as np
import pandas as pd
from scipy.special import ndtr

from ..adaptation.strategies import fit_ridge, predict
from ..evaluation.metrics import metrics


METHODS = ["U0_point", "U1_global", "U2_state", "U3_ensemble"]


def fit_expanding_ensemble(train: pd.DataFrame, feature_names: list[str], cfg: dict[str, Any]) -> list[Any]:
    models = []
    for fraction in cfg["uncertainty_ensemble_fractions"]:
        n = max(20, int(len(train) * fraction))
        models.append(fit_ridge(train.iloc[:n][feature_names], train.iloc[:n].target.to_numpy(), cfg["ridge_alpha"]))
    return models


def ensemble_predictions(models: list[Any], X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    values = np.stack([predict(model, X) for model in models], axis=1)
    return values.mean(axis=1), values.std(axis=1)


def uncertainty_state(X: pd.DataFrame, max_z: np.ndarray, train_label_std: float) -> np.ndarray:
    volatility = np.abs(X["last_si"].to_numpy() - X["si_mean_3"].to_numpy()) / max(train_label_std, 1e-9)
    return np.where(max_z > 3, "high", np.where(volatility > 1.0, "medium", "low"))


def _q(values: np.ndarray, confidence: float) -> float:
    return float(np.quantile(np.abs(values), confidence, method="higher"))


def calibrate_uncertainty(validation: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    residuals = np.concatenate([record["y"] - record["base_pred"] for record in validation])
    states = np.concatenate([record["state"] for record in validation])
    global_q = _q(residuals, cfg["uncertainty_confidence"])
    state_q = {}
    for state in np.unique(states):
        values = residuals[states == state]
        if len(values) >= cfg["uncertainty_state_min_rows"]:
            state_q[str(state)] = _q(values, cfg["uncertainty_confidence"])
    clean = next((record for record in validation if record.get("scenario") == "clean"), validation[0])
    residual_floor = max(float(np.median(np.abs(clean["y"] - clean["base_pred"]))), 1e-6)
    standardized = []
    for record in validation:
        scale = np.sqrt(record["ensemble_std"] ** 2 + residual_floor ** 2)
        standardized.append(np.abs(record["y"] - record["ensemble_mean"]) / scale)
    ensemble_multiplier = _q(np.concatenate(standardized), cfg["uncertainty_confidence"])
    return {"global_q": global_q, "state_q": state_q, "residual_floor": residual_floor, "ensemble_multiplier": ensemble_multiplier, "confidence": cfg["uncertainty_confidence"], "validation_rows": int(len(residuals)), "state_rows": {str(state): int((states == state).sum()) for state in np.unique(states)}}


def _ece(prob: np.ndarray, event: np.ndarray, bins: int) -> float:
    ids = np.minimum((prob * bins).astype(int), bins - 1)
    total = 0.0
    for bin_id in range(bins):
        take = ids == bin_id
        if take.any():
            total += float(take.mean() * abs(prob[take].mean() - event[take].mean()))
    return total


def evaluate_uncertainty(record: dict[str, Any], calibration: dict[str, Any], event_threshold: float, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    y = record["y"]
    base = record["base_pred"]
    ensemble_mean = record["ensemble_mean"]
    ensemble_std = record["ensemble_std"]
    state = record["state"]
    event = y > event_threshold
    result = []
    for method in METHODS:
        if method == "U0_point":
            mean = base; width = np.zeros(len(y)); sigma = np.full(len(y), 1e-9); prob = (base > event_threshold).astype(float)
        elif method == "U1_global":
            mean = base; width = np.full(len(y), calibration["global_q"]); sigma = width / 1.6448536269514722; prob = ndtr((mean - event_threshold) / np.maximum(sigma, 1e-9))
        elif method == "U2_state":
            mean = base; width = np.array([calibration["state_q"].get(str(key), calibration["global_q"]) for key in state]); sigma = width / 1.6448536269514722; prob = ndtr((mean - event_threshold) / np.maximum(sigma, 1e-9))
        else:
            mean = ensemble_mean
            scale = np.sqrt(ensemble_std ** 2 + calibration["residual_floor"] ** 2)
            width = calibration["ensemble_multiplier"] * scale
            sigma = width / 1.6448536269514722
            prob = ndtr((mean - event_threshold) / np.maximum(sigma, 1e-9))
        coverage = float((np.abs(y - mean) <= width + 1e-12).mean())
        item = {"method": method, "scenario": record["scenario"], "split": record["split"], "seed": record.get("seed"), "n": len(y), "rmse": metrics(y, mean)["rmse"], "coverage": coverage, "overconfidence": 1 - coverage, "mean_width": float(np.mean(2 * width)), "brier": float(np.mean((prob - event) ** 2)), "ece": _ece(prob, event, cfg["uncertainty_ece_bins"]), "event_rate": float(event.mean())}
        result.append(item)
    return result
