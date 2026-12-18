"""Small reliability helpers for the E7 controlled runtime comparisons."""

from __future__ import annotations

import numpy as np


def calibration_radius(y: np.ndarray, prediction: np.ndarray, nominal: float = .95) -> float:
    """Empirical absolute-residual radius, using a pre-holdout calibration split only."""
    y = np.asarray(y, dtype=float).reshape(-1)
    prediction = np.asarray(prediction, dtype=float).reshape(-1)
    if not 0 < nominal < 1 or y.shape != prediction.shape or not len(y):
        raise ValueError("Invalid interval calibration inputs")
    finite = np.isfinite(y) & np.isfinite(prediction)
    if not finite.any():
        raise ValueError("Interval calibration requires finite residuals")
    return float(np.quantile(np.abs(y[finite] - prediction[finite]), nominal))


def interval_coverage(y: np.ndarray, prediction: np.ndarray, radius: float) -> float:
    """Fraction of finite outputs/labels inside the fixed pre-holdout interval."""
    y = np.asarray(y, dtype=float).reshape(-1)
    prediction = np.asarray(prediction, dtype=float).reshape(-1)
    if y.shape != prediction.shape or not len(y) or not np.isfinite(radius) or radius < 0:
        raise ValueError("Invalid interval evaluation inputs")
    finite = np.isfinite(y) & np.isfinite(prediction)
    if not finite.any():
        raise ValueError("Interval evaluation requires finite residuals")
    return float(np.mean(np.abs(y[finite] - prediction[finite]) <= radius))
