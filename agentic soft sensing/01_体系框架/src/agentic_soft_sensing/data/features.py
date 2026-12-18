from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .loaders import DatasetBundle


@dataclass
class FeatureBuildResult:
    frame: pd.DataFrame
    feature_names: list[str]
    feature_units: dict[str, str | None]
    skipped: dict[str, int]
    config: dict[str, Any]


def _unit(description: str) -> str | None:
    if not isinstance(description, str):
        return None
    if "," not in description:
        return None
    value = description.rsplit(",", 1)[-1].strip()
    return {"%": "percent", "°C": "degC", "m3/min": "m3_per_min", "m3/h": "m3_per_hour", "kgf/cm2": "kgf_per_cm2"}.get(value, value)


def feature_schema(bundle: DatasetBundle) -> tuple[list[str], dict[str, str | None]]:
    process_columns = [column for column in bundle.process.columns if column != "dt"]
    feature_names = [f"latest__{column}" for column in process_columns] + [f"mean6h__{column}" for column in process_columns]
    feature_names += ["last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h", "sensor_age_minutes"]
    descriptions = dict(zip(bundle.symbols["symbol"], bundle.symbols["description"]))
    units = {f"latest__{column}": _unit(descriptions.get(column, "")) for column in process_columns}
    units.update({f"mean6h__{column}": _unit(descriptions.get(column, "")) for column in process_columns})
    units.update({"last_si": "percent", "si_mean_3": "percent", "si_age_minutes": "minutes", "released_label_count_24h": "count", "sensor_age_minutes": "minutes"})
    return feature_names, units


def build_mendeley_features(bundle: DatasetBundle, horizon_minutes: int = 60, sensor_delay_minutes: int = 0, label_release_lag_minutes: int = 0, history_window_hours: int = 6, min_sensor_rows: int = 6, min_released_labels: int = 3) -> FeatureBuildResult:
    if bundle.dataset_id != "mendeley_blast_furnace":
        raise ValueError("This feature builder is specific to the Mendeley schema")
    if horizon_minutes <= 0 or sensor_delay_minutes < 0 or label_release_lag_minutes < 0:
        raise ValueError("Invalid horizon or delay")
    process = bundle.process.sort_values("dt").reset_index(drop=True)
    labels = bundle.labels.sort_values("dt").reset_index(drop=True)
    process_columns = [column for column in process.columns if column != "dt"]
    process_times = process["dt"].to_numpy(dtype="datetime64[ns]")
    label_times = labels["dt"].to_numpy(dtype="datetime64[ns]")
    release_times = label_times + np.timedelta64(label_release_lag_minutes, "m")
    values = process[process_columns].to_numpy(dtype=float)
    targets = labels["Si"].to_numpy(dtype=float)
    feature_names, units = feature_schema(bundle)
    rows: list[dict[str, Any]] = []
    skipped = {"insufficient_sensor_history": 0, "insufficient_released_labels": 0}
    for target_index, target_time in enumerate(label_times):
        origin = target_time - np.timedelta64(horizon_minutes, "m")
        process_cutoff = origin - np.timedelta64(sensor_delay_minutes, "m")
        end = int(np.searchsorted(process_times, process_cutoff, side="right"))
        start = int(np.searchsorted(process_times, process_cutoff - np.timedelta64(history_window_hours, "h"), side="right"))
        if end - start < min_sensor_rows or end == 0:
            skipped["insufficient_sensor_history"] += 1
            continue
        released_end = int(np.searchsorted(release_times, origin, side="right"))
        if released_end < min_released_labels:
            skipped["insufficient_released_labels"] += 1
            continue
        latest = values[end - 1]
        means = np.nanmean(values[start:end], axis=0)
        recent = targets[max(0, released_end - 3):released_end]
        recent_24_start = int(np.searchsorted(release_times, origin - np.timedelta64(24, "h"), side="left"))
        row = {"target_time": pd.Timestamp(target_time), "origin_time": pd.Timestamp(origin), "target": float(targets[target_index])}
        row.update({f"latest__{column}": float(latest[index]) for index, column in enumerate(process_columns)})
        row.update({f"mean6h__{column}": float(means[index]) for index, column in enumerate(process_columns)})
        row.update({
            "last_si": float(targets[released_end - 1]),
            "si_mean_3": float(np.mean(recent)),
            "si_age_minutes": float((origin - label_times[released_end - 1]) / np.timedelta64(1, "m")),
            "released_label_count_24h": float(released_end - recent_24_start),
            "sensor_age_minutes": float((origin - process_times[end - 1]) / np.timedelta64(1, "m")),
        })
        rows.append(row)
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise ValueError("Feature builder produced no rows; check history and release-lag settings")
    return FeatureBuildResult(frame=frame, feature_names=feature_names, feature_units=units, skipped=skipped, config={"horizon_minutes": horizon_minutes, "sensor_delay_minutes": sensor_delay_minutes, "label_release_lag_minutes": label_release_lag_minutes, "history_window_hours": history_window_hours, "min_sensor_rows": min_sensor_rows, "min_released_labels": min_released_labels})
