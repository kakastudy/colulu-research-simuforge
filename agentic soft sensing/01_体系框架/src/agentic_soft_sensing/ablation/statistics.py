from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd


def rolling_folds(frame: pd.DataFrame, train_ends: list[float], validation_fraction: float, test_fraction: float) -> list[dict[str, Any]]:
    frame = frame.sort_values("target_time").reset_index(drop=True)
    n = len(frame)
    if not train_ends or train_ends != sorted(set(train_ends)) or min(train_ends) <= 0 or validation_fraction <= 0 or test_fraction <= 0:
        raise ValueError("Rolling folds require increasing positive train fractions and positive validation/test fractions")
    folds = []
    for index, end in enumerate(train_ends):
        train_end = int(n * end)
        validation_end = int(n * (end + validation_fraction))
        test_end = int(n * (end + validation_fraction + test_fraction))
        if min(train_end, validation_end - train_end, test_end - validation_end) < 2 or test_end > n:
            raise ValueError(f"Invalid rolling fold {index}: insufficient rows or out of range")
        train = frame.iloc[:train_end].copy().reset_index(drop=True)
        validation = frame.iloc[train_end:validation_end].copy().reset_index(drop=True)
        test = frame.iloc[validation_end:test_end].copy().reset_index(drop=True)
        if train.target_time.max() >= validation.target_time.min() or validation.target_time.max() >= test.target_time.min():
            raise ValueError(f"Rolling fold {index} has overlapping split boundaries")
        if folds and folds[-1]["test"].target_time.max() >= test.target_time.min():
            raise ValueError("Rolling held-out tests overlap")
        folds.append({"fold": index, "train_end_fraction": end, "train": train, "validation": validation, "test": test, "summary": {name: {"rows": len(part), "start": str(part.target_time.min()), "end": str(part.target_time.max())} for name, part in (("train", train), ("validation", validation), ("test", test))}})
    return folds


def block_errors(times: pd.Series, y: np.ndarray, predictions: dict[str, np.ndarray], block_days: int) -> list[dict[str, Any]]:
    times = pd.to_datetime(times).reset_index(drop=True)
    y = np.asarray(y, dtype=float).reshape(-1)
    if len(times) != len(y) or not len(y):
        raise ValueError("Block evaluation needs equally sized nonempty arrays")
    if block_days <= 0:
        raise ValueError("Block days must be positive")
    origin = times.min().normalize()
    ids = ((times - origin).dt.total_seconds() // (block_days * 86400)).astype(int).to_numpy()
    rows = []
    for block in np.unique(ids):
        take = ids == block
        for variant, values in predictions.items():
            if values is None:
                continue
            values = np.asarray(values, dtype=float).reshape(-1)
            if len(values) != len(y) or not np.isfinite(values[take]).all():
                raise ValueError(f"Invalid block prediction for {variant}")
            error = y[take] - values[take]
            rows.append({"block": int(block), "variant": variant, "n": int(take.sum()), "sse": float(np.sum(error ** 2)), "mae_sum": float(np.sum(np.abs(error))), "start": str(times[take].min()), "end": str(times[take].max())})
    return rows


def paired_bootstrap(rows: list[dict[str, Any]], baseline: str, variant: str, resamples: int, seed: int, minimum_blocks_per_fold: int = 3, confidence: float = .95) -> dict[str, Any]:
    if not 0 < confidence < 1 or resamples < 1:
        raise ValueError("Invalid bootstrap confidence or resamples")
    grouped = defaultdict(list)
    for row in rows:
        if row["variant"] in (baseline, variant):
            grouped[(row["fold"], row["block"], row["variant"])].append(row)
    grouped_values = defaultdict(dict)
    for (fold, block, key), items in grouped.items():
        n = sum(item["n"] for item in items)
        grouped_values[(fold, block)][key] = (n, sum(item["sse"] for item in items))
    blocks = defaultdict(list)
    for (fold, block), pair in sorted(grouped_values.items()):
        if baseline not in pair or variant not in pair or pair[baseline][0] != pair[variant][0]:
            continue
        n, base_sse = pair[baseline]
        _, variant_sse = pair[variant]
        blocks[fold].append((n, base_sse, variant_sse))
    folds = sorted(blocks)
    if not folds or any(len(blocks[fold]) < minimum_blocks_per_fold for fold in folds):
        return {"baseline": baseline, "variant": variant, "n_folds": len(folds), "n_blocks": sum(len(v) for v in blocks.values()), "delta_rmse": None, "ci_low": None, "ci_high": None, "p_value": None, "p_holm": None, "resamples": resamples, "status": "insufficient_blocks"}
    def delta(selected):
        n = sum(item[0] for item in selected)
        base = sum(item[1] for item in selected)
        alt = sum(item[2] for item in selected)
        return float(np.sqrt(alt / n) - np.sqrt(base / n))
    observed = delta([item for fold in folds for item in blocks[fold]])
    rng = np.random.default_rng(seed)
    samples = []
    for _ in range(resamples):
        selected = []
        for fold in folds:
            items = blocks[fold]
            selected.extend(items[int(i)] for i in rng.integers(0, len(items), size=len(items)))
        samples.append(delta(selected))
    low_q = (1 - confidence) / 2 * 100
    low, high = np.percentile(samples, [low_q, 100 - low_q])
    positive = sum(value >= 0 for value in samples)
    negative = sum(value <= 0 for value in samples)
    p = min(1.0, 2 * min((positive + 1) / (resamples + 1), (negative + 1) / (resamples + 1)))
    return {"baseline": baseline, "variant": variant, "n_folds": len(folds), "n_blocks": sum(len(v) for v in blocks.values()), "delta_rmse": observed, "ci_low": float(low), "ci_high": float(high), "p_value": float(p), "p_holm": None, "resamples": resamples, "status": "ok"}


def holm_adjust(rows: list[dict[str, Any]], group_fields: list[str]) -> list[dict[str, Any]]:
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row.get(key) for key in group_fields)].append(row)
    for items in groups.values():
        valid = sorted((row for row in items if row.get("p_value") is not None), key=lambda row: row["p_value"])
        running = 0.0
        for index, row in enumerate(valid):
            running = max(running, min(1.0, (len(valid) - index) * row["p_value"]))
            row["p_holm"] = float(running)
    return rows


def aggregate_metrics(rows: list[dict[str, Any]], keys: list[str], fields: list[str]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[tuple(row.get(key) for key in keys)].append(row)
    result = []
    for key, items in sorted(grouped.items(), key=lambda pair: tuple(str(value) for value in pair[0])):
        row = dict(zip(keys, key)); row["n_runs"] = len(items)
        for field in fields:
            values = [item[field] for item in items if item.get(field) is not None]
            row[field + "_mean"] = float(np.mean(values)) if values else None
            row[field + "_std"] = float(np.std(values)) if values else None
            row[field + "_n"] = len(values)
        if "n" in items[0] and "rmse" in items[0]:
            finite = [item for item in items if item.get("n") and item.get("rmse") is not None]
            row["pooled_rmse"] = float(np.sqrt(sum(item["n"] * item["rmse"] ** 2 for item in finite) / sum(item["n"] for item in finite))) if finite else None
        result.append(row)
    return result
