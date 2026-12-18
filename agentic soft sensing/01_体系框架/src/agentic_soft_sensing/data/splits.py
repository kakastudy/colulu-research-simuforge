from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class SplitResult:
    frame: pd.DataFrame
    summary: dict[str, Any]


def chronological_split(frame: pd.DataFrame, train_fraction: float = 0.70, validation_fraction: float = 0.15, test_fraction: float = 0.15, time_column: str = "target_time", purge_minutes: int = 0) -> SplitResult:
    if not np.isclose(train_fraction + validation_fraction + test_fraction, 1.0):
        raise ValueError("Split fractions must sum to 1")
    if min(train_fraction, validation_fraction, test_fraction) <= 0:
        raise ValueError("Split fractions must be positive")
    if purge_minutes < 0:
        raise ValueError("Purge must be nonnegative")
    frame = frame.sort_values(time_column).reset_index(drop=True).copy()
    n = len(frame)
    train_end = int(n * train_fraction)
    validation_end = int(n * (train_fraction + validation_fraction))
    if min(train_end, validation_end - train_end, n - validation_end) < 2:
        raise ValueError("Not enough rows for chronological split")
    frame["split"] = "train"
    frame.loc[train_end:validation_end - 1, "split"] = "validation"
    frame.loc[validation_end:, "split"] = "test"
    if purge_minutes:
        train_cutoff = frame.loc[train_end, time_column] - pd.Timedelta(minutes=purge_minutes)
        val_cutoff = frame.loc[validation_end, time_column] - pd.Timedelta(minutes=purge_minutes)
        frame.loc[(frame["split"] == "train") & (frame[time_column] >= train_cutoff), "split"] = "purged"
        frame.loc[(frame["split"] == "validation") & (frame[time_column] >= val_cutoff), "split"] = "purged"
    summary = {}
    for split in ("train", "validation", "test", "purged"):
        subset = frame[frame["split"] == split]
        if len(subset):
            summary[split] = {"rows": len(subset), "start": str(subset[time_column].min()), "end": str(subset[time_column].max())}
    if frame.loc[frame["split"] == "train", time_column].max() >= frame.loc[frame["split"] == "validation", time_column].min():
        raise ValueError("Train/validation overlap")
    if frame.loc[frame["split"] == "validation", time_column].max() >= frame.loc[frame["split"] == "test", time_column].min():
        raise ValueError("Validation/test overlap")
    return SplitResult(frame=frame, summary=summary)


def rolling_splits(frame: pd.DataFrame, n_splits: int = 3, initial_fraction: float = 0.5, test_fraction: float = 0.1) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    frame = frame.sort_values("target_time").reset_index(drop=True)
    n = len(frame)
    initial = int(n * initial_fraction)
    step = int(n * test_fraction)
    if n_splits < 1 or initial <= 0 or step <= 0 or initial + n_splits * step > n:
        raise ValueError("Invalid rolling split configuration")
    return [(frame.iloc[:initial + i * step].copy(), frame.iloc[initial + i * step:initial + (i + 1) * step].copy()) for i in range(n_splits)]
