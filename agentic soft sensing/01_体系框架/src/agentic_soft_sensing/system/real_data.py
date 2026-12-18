from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class RealData:
    """Chronological single-asset data; held-out labels are never passed to fitting helpers."""

    frames: dict[str, pd.DataFrame]
    feature_names: list[str]
    release_lag_minutes: int
    shadow_labels_available: bool = True
    truth: dict[str, np.ndarray] = field(default_factory=dict)
    events: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    retain_predictions: bool = True

    @property
    def times(self) -> dict[str, pd.DatetimeIndex]:
        return {name: pd.DatetimeIndex(frame.target_time) for name, frame in self.frames.items()}

    @property
    def origins(self) -> dict[str, pd.DatetimeIndex]:
        return {name: pd.DatetimeIndex(frame.origin_time) for name, frame in self.frames.items()}

    def X(self, split: str) -> pd.DataFrame:
        return self.frames[split][self.feature_names].reset_index(drop=True)

    def y(self, split: str) -> np.ndarray:
        return self.frames[split].target.to_numpy(dtype=float)

    @property
    def train_X(self) -> pd.DataFrame: return self.X("train")
    @property
    def train_y(self) -> np.ndarray: return self.y("train")
    @property
    def validation_X(self) -> pd.DataFrame: return self.X("validation")
    @property
    def validation_y(self) -> np.ndarray: return self.y("validation")
    @property
    def shadow_X(self) -> pd.DataFrame: return self.X("shadow")
    @property
    def shadow_y(self) -> np.ndarray | None: return self.y("shadow") if self.shadow_labels_available else None
    @property
    def test_X(self) -> pd.DataFrame: return self.X("test")
    @property
    def test_y(self) -> np.ndarray: return self.y("test")

    def summary(self) -> dict[str, Any]:
        return {name: {"rows": len(frame), "target_start": str(frame.target_time.min()), "target_end": str(frame.target_time.max()), "origin_start": str(frame.origin_time.min()), "origin_end": str(frame.origin_time.max())} for name, frame in self.frames.items()}


def released_before(frame: pd.DataFrame, boundary: pd.Timestamp, lag: int) -> np.ndarray:
    """A label is available at or before the supplied forecast origin, never later."""
    releases = pd.to_datetime(frame.target_time).to_numpy(dtype="datetime64[ns]") + np.timedelta64(lag, "m")
    return releases <= pd.Timestamp(boundary).to_datetime64()


def split_real_frame(frame: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, pd.DataFrame]:
    frame = frame.sort_values("target_time").reset_index(drop=True).copy()
    fractions = [float(cfg[key]) for key in ("train_fraction", "validation_fraction", "shadow_fraction", "test_fraction")]
    if not np.isclose(sum(fractions), 1.0) or min(fractions) <= 0:
        raise ValueError("Real split fractions must be positive and sum to one")
    cuts = np.cumsum(fractions)[:-1]
    boundaries = [int(len(frame) * value) for value in cuts]
    if min([boundaries[0], boundaries[1] - boundaries[0], boundaries[2] - boundaries[1], len(frame) - boundaries[2]]) < 2:
        raise ValueError("Not enough rows for four chronological real-data splits")
    output = {name: frame.iloc[start:end].reset_index(drop=True).copy() for name, start, end in zip(("train", "validation", "shadow", "test"), [0, *boundaries], [*boundaries, len(frame)])}
    for left, right in zip(("train", "validation", "shadow"), ("validation", "shadow", "test")):
        if output[left].target_time.max() >= output[right].target_time.min():
            raise ValueError(f"Overlapping real splits: {left}/{right}")
    return output
