"""Paired 7-day block statistics for nested feedback comparisons."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..ablation.statistics import holm_adjust


def _blocks(frame: pd.DataFrame, variant: str, baseline: str, days: int) -> dict[str, list[tuple[int, float, float]]]:
    frame = frame.copy(); frame["target_time"] = pd.to_datetime(frame.target_time)
    frame = frame.dropna(subset=["y_true", variant, baseline]); frame = frame.drop_duplicates(["fold", "target_time"], keep="first")
    frame["variant_sse"] = (frame.y_true - frame[variant]) ** 2; frame["baseline_sse"] = (frame.y_true - frame[baseline]) ** 2
    grouped = {}
    for fold, part in frame.groupby("fold", sort=True):
        part = part.copy(); part["block"] = ((part.target_time - part.target_time.min().normalize()).dt.total_seconds() // (days * 86400)).astype(int)
        grouped[str(fold)] = [(int(x.n), float(x.variant_sse), float(x.baseline_sse)) for x in part.groupby("block", sort=True).agg(n=("target_time", "size"), variant_sse=("variant_sse", "sum"), baseline_sse=("baseline_sse", "sum")).itertuples()]
    return grouped


def paired_bootstrap(frame: pd.DataFrame, variant: str, baseline: str, days: int = 7, resamples: int = 1000, seed: int = 2026) -> dict[str, Any]:
    grouped = _blocks(frame, variant, baseline, days); folds = sorted(grouped); n_blocks = sum(len(grouped[f]) for f in folds)
    out = {"variant": variant, "baseline": baseline, "n_folds": len(folds), "n_blocks": n_blocks, "n_targets": sum(x[0] for f in folds for x in grouped[f]), "delta_rmse": None, "ci_low": None, "ci_high": None, "p_value": None, "p_holm": None, "resamples": resamples, "status": "insufficient_blocks", "fold_deltas": {}, "unit": "7-day paired target blocks; stratified by disjoint fold"}
    if len(folds) < 1 or any(len(grouped[f]) < 3 for f in folds): return out
    def metric(items):
        n = sum(x[0] for x in items); return float(np.sqrt(sum(x[1] for x in items) / n) - np.sqrt(sum(x[2] for x in items) / n))
    all_blocks = [x for f in folds for x in grouped[f]]; observed = metric(all_blocks); rng = np.random.default_rng(seed); samples = []
    for _ in range(resamples):
        picked = []
        for fold in folds:
            items = grouped[fold]; picked.extend(items[int(i)] for i in rng.integers(0, len(items), size=len(items)))
        samples.append(metric(picked))
    low, high = np.percentile(samples, [2.5, 97.5]); positive = sum(x >= 0 for x in samples); negative = sum(x <= 0 for x in samples)
    p = min(1.0, 2 * min((positive + 1) / (resamples + 1), (negative + 1) / (resamples + 1)))
    out.update(delta_rmse=observed, ci_low=float(low), ci_high=float(high), p_value=float(p), status="ok", fold_deltas={f: metric(grouped[f]) for f in folds})
    return out


def real_statistics(predictions: pd.DataFrame, comparisons: list[tuple[str, str]], days: int = 7, resamples: int = 1000, seed: int = 2026) -> list[dict[str, Any]]:
    rows = []
    for lag, frame in predictions.groupby("release_lag_minutes", sort=True):
        for variant, baseline in comparisons:
            if variant not in frame or baseline not in frame: continue
            rows.append({"release_lag_minutes": int(lag), **paired_bootstrap(frame, variant, baseline, days, resamples, seed)})
    return holm_adjust(rows, ["release_lag_minutes"])
