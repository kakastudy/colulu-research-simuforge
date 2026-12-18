from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float | int | None]:
    y_true = np.asarray(y_true, dtype=float).reshape(-1)
    y_pred = np.asarray(y_pred, dtype=float).reshape(-1)
    if len(y_true) != len(y_pred) or len(y_true) == 0:
        raise ValueError("Metric inputs must be nonempty and equally sized")
    if not np.isfinite(y_true).all() or not np.isfinite(y_pred).all():
        raise ValueError("Metrics require finite values")
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    mae = float(mean_absolute_error(y_true, y_pred))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) >= 2 and np.var(y_true) > 0 else None
    return {"n": int(len(y_true)), "rmse": rmse, "mae": mae, "r2": r2, "bias": float(np.mean(y_pred - y_true))}


def block_bootstrap_rmse(y_true: np.ndarray, y_pred: np.ndarray, times: pd.Series, block_days: int = 7, resamples: int = 200, seed: int = 42) -> dict[str, float | int | None]:
    y_true = np.asarray(y_true, dtype=float).reshape(-1)
    y_pred = np.asarray(y_pred, dtype=float).reshape(-1)
    times = pd.to_datetime(times).reset_index(drop=True)
    if len(times) != len(y_true):
        raise ValueError("Times and values must align")
    origin = times.min().normalize()
    block_ids = ((times - origin).dt.total_seconds() // (block_days * 86400)).astype(int).to_numpy()
    groups = [np.where(block_ids == block)[0] for block in np.unique(block_ids)]
    if len(groups) < 3:
        return {"ci_low": None, "ci_high": None, "blocks": len(groups), "resamples": resamples}
    rng = np.random.default_rng(seed)
    values: list[float] = []
    for _ in range(resamples):
        selected = rng.integers(0, len(groups), size=len(groups))
        indices = np.concatenate([groups[int(index)] for index in selected])
        values.append(float(np.sqrt(np.mean((y_true[indices] - y_pred[indices]) ** 2))))
    low, high = np.percentile(values, [2.5, 97.5])
    return {"ci_low": float(low), "ci_high": float(high), "blocks": len(groups), "resamples": resamples}


def monthly_metrics(frame: pd.DataFrame, y_true: np.ndarray, y_pred: np.ndarray) -> list[dict[str, Any]]:
    data = frame[["target_time"]].copy()
    data["y_true"] = np.asarray(y_true).reshape(-1)
    data["y_pred"] = np.asarray(y_pred).reshape(-1)
    data["month"] = data["target_time"].dt.to_period("M").astype(str)
    return [{"month": month, **metrics(group["y_true"].to_numpy(), group["y_pred"].to_numpy())} for month, group in data.groupby("month", sort=True)]
