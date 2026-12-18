"""Causal feature discovery and a versioned operator registry for 2.0."""

from typing import Any

import numpy as np
import pandas as pd

from ..data.features import FeatureBuildResult, _unit
from ..data.loaders import DatasetBundle
from .contracts import OperatorSpec


DYNAMIC_LABEL = ("si_lag2", "si_lag3", "si_mean_6", "si_std_3", "si_std_6", "si_trend_3")
PROCESS_FEATURES = ("pressure_balance_residual", "gas_h2_co2_ratio", "oxygen_to_blast_ratio", "top_temperature_spread", "peripheral_temperature_spread", "peripheral_temperature_mean")


def _rolling_values(values: np.ndarray, times: np.ndarray, origins: np.ndarray, hours: int) -> tuple[np.ndarray, np.ndarray]:
    end = np.searchsorted(times, origins, side="right")
    start = np.searchsorted(times, origins - np.timedelta64(hours, "h"), side="right")
    finite = np.isfinite(values)
    clean = np.where(finite, values, 0.0)
    count = np.vstack([np.zeros(values.shape[1], dtype=int), np.cumsum(finite, axis=0)])
    sums = np.vstack([np.zeros(values.shape[1]), np.cumsum(clean, axis=0)])
    squares = np.vstack([np.zeros(values.shape[1]), np.cumsum(clean * clean, axis=0)])
    n = count[end] - count[start]
    total = sums[end] - sums[start]
    square = squares[end] - squares[start]
    mean = np.divide(total, n, out=np.full_like(total, np.nan), where=n > 0)
    variance = np.divide(square, n, out=np.full_like(total, np.nan), where=n > 1) - mean * mean
    std = np.sqrt(np.maximum(variance, 0.0))
    enough = n >= max(2, int(np.ceil(hours / 2)))
    mean[~enough] = np.nan
    std[~enough] = np.nan
    return mean, std


def _lag_values(values: np.ndarray, times: np.ndarray, origins: np.ndarray, hours: int, max_staleness_hours: int) -> np.ndarray:
    cutoff = origins - np.timedelta64(hours, "h")
    idx = np.searchsorted(times, cutoff, side="right") - 1
    valid = idx >= 0
    if valid.any():
        age = (cutoff[valid] - times[idx[valid]]) / np.timedelta64(1, "h")
        valid[valid] = age <= max_staleness_hours
    out = np.full((len(origins), values.shape[1]), np.nan)
    out[valid] = values[idx[valid]]
    return out


def _spread(values: np.ndarray) -> np.ndarray:
    valid = np.isfinite(values)
    minimum = np.min(np.where(valid, values, np.inf), axis=1)
    maximum = np.max(np.where(valid, values, -np.inf), axis=1)
    count = valid.sum(axis=1)
    result = maximum - minimum
    result[count < 2] = np.nan
    return result


def _mean(values: np.ndarray) -> np.ndarray:
    valid = np.isfinite(values)
    count = valid.sum(axis=1)
    result = np.divide(np.where(valid, values, 0).sum(axis=1), count, out=np.full(len(values), np.nan), where=count > 0)
    return result


def build_dynamic_features(bundle: DatasetBundle, base: FeatureBuildResult, cfg: dict[str, Any]) -> pd.DataFrame:
    """Build features at each forecast origin, never from a future process/label row."""
    if bundle.dataset_id != "mendeley_blast_furnace":
        raise ValueError("2.0 dynamic feature builder currently supports the Mendeley schema")
    process = bundle.process.sort_values("dt").reset_index(drop=True)
    labels = bundle.labels.sort_values("dt").reset_index(drop=True)
    sensors = [c for c in process.columns if c != "dt"]
    times = process["dt"].to_numpy(dtype="datetime64[ns]")
    values = process[sensors].to_numpy(dtype=float)
    origins = base.frame["origin_time"].to_numpy(dtype="datetime64[ns]")
    latest_idx = np.searchsorted(times, origins, side="right") - 1
    latest = np.full((len(origins), len(sensors)), np.nan)
    valid = latest_idx >= 0
    latest[valid] = values[latest_idx[valid]]
    data: dict[str, np.ndarray] = {}
    lag_hours = [int(x) for x in cfg.get("lag_hours", [1, 3, 6, 12])]
    window_hours = [int(x) for x in cfg.get("window_hours", [3, 12])]
    max_stale = int(cfg.get("max_staleness_hours", 2))
    for lag in lag_hours:
        lagged = _lag_values(values, times, origins, lag, max_stale)
        for j, sensor in enumerate(sensors):
            data[f"lag{lag}h__{sensor}"] = lagged[:, j]
        if lag in (1, 6):
            for j, sensor in enumerate(sensors):
                data[f"diff{lag}h__{sensor}"] = latest[:, j] - lagged[:, j]
    for window in window_hours:
        means, stds = _rolling_values(values, times, origins, window)
        for j, sensor in enumerate(sensors):
            data[f"mean{window}h__{sensor}"] = means[:, j]
            data[f"std{window}h__{sensor}"] = stds[:, j]
    index = {s: i for i, s in enumerate(sensors)}
    def col(name):
        return latest[:, index[name]] if name in index else np.full(len(origins), np.nan)
    if all(s in index for s in ("dP", "dPu", "dPl")):
        data["pressure_balance_residual"] = col("dP") - col("dPu") - col("dPl")
    if all(s in index for s in ("H2", "CO2")):
        data["gas_h2_co2_ratio"] = np.divide(col("H2"), col("CO2"), out=np.full(len(origins), np.nan), where=np.isfinite(col("CO2")) & (col("CO2") > 0))
    if all(s in index for s in ("Fo", "Fb")):
        data["oxygen_to_blast_ratio"] = np.divide(col("Fo"), 60.0 * col("Fb"), out=np.full(len(origins), np.nan), where=np.isfinite(col("Fb")) & (col("Fb") > 0))
    top = [s for s in ("Tt1", "Tt2", "Tt3", "Tt4") if s in index]
    peripheral = [s for s in ("Tp1", "Tp2", "Tp3", "Tp4", "Tp5", "Tp6", "Tp7", "Tp8", "Tp9", "Tp10") if s in index]
    if top:
        data["top_temperature_spread"] = _spread(latest[:, [index[s] for s in top]])
    if peripheral:
        data["peripheral_temperature_spread"] = _spread(latest[:, [index[s] for s in peripheral]])
        data["peripheral_temperature_mean"] = _mean(latest[:, [index[s] for s in peripheral]])
    label_times = labels["dt"].to_numpy(dtype="datetime64[ns]")
    release = label_times + np.timedelta64(int(base.config["label_release_lag_minutes"]), "m")
    label_values = labels["Si"].to_numpy(dtype=float)
    released_end = np.searchsorted(release, origins, side="right")
    for name in DYNAMIC_LABEL:
        data[name] = np.full(len(origins), np.nan)
    for i, end in enumerate(released_end):
        if end >= 2:
            data["si_lag2"][i] = label_values[end - 2]
        if end >= 3:
            data["si_lag3"][i] = label_values[end - 3]
            data["si_mean_6"][i] = np.mean(label_values[max(0, end - 6):end])
            data["si_std_3"][i] = np.std(label_values[end - 3:end])
            data["si_std_6"][i] = np.std(label_values[max(0, end - 6):end])
            elapsed = (label_times[end - 1] - label_times[end - 3]) / np.timedelta64(1, "h")
            if elapsed > 0:
                data["si_trend_3"][i] = (label_values[end - 1] - label_values[end - 3]) / elapsed
    return pd.DataFrame(data, index=base.frame.index)


def feature_groups(names: list[str]) -> dict[str, list[str]]:
    return {
        "label_history": [n for n in names if n in DYNAMIC_LABEL],
        "sensor_lag": [n for n in names if n.startswith("lag") and "__" in n],
        "sensor_rolling": [n for n in names if n.startswith(("mean3h__", "mean12h__", "std3h__", "std12h__", "diff1h__", "diff6h__"))],
        "process": [n for n in names if n in PROCESS_FEATURES],
    }


def operator_registry(bundle: DatasetBundle, feature_names: list[str]) -> dict[str, Any]:
    descriptions = dict(zip(bundle.symbols["symbol"], bundle.symbols["description"]))
    operators = {
        "op.base_latest": OperatorSpec("op.base_latest", "1.0.0", "Latest process value at or before forecast origin", ("process.dt", "process.sensor")),
        "op.base_mean6h": OperatorSpec("op.base_mean6h", "1.0.0", "Six-hour causal process mean", ("process.dt", "process.sensor")),
        "op.base_sensor_age": OperatorSpec("op.base_sensor_age", "1.0.0", "Age of latest process observation at forecast origin", ("process.dt",), unit="minutes"),
        "op.base_label_history": OperatorSpec("op.base_label_history", "1.0.0", "Released-label history from the v1 causal builder", ("label.dt", "label.Si", "label_release_lag"), unit="percent"),
        "op.sensor_lag": OperatorSpec("op.sensor_lag", "2.0.0", "Last observation at or before origin minus lag; stale values rejected", ("process.dt", "process.sensor")),
        "op.sensor_window": OperatorSpec("op.sensor_window", "2.0.0", "Causal trailing mean/std; minimum coverage enforced", ("process.dt", "process.sensor")),
        "op.sensor_diff": OperatorSpec("op.sensor_diff", "2.0.0", "Current minus lagged process value", ("process.dt", "process.sensor")),
        "op.label_history": OperatorSpec("op.label_history", "2.0.0", "Released-label history only; target release must be <= forecast origin", ("label.dt", "label.Si", "label_release_lag"), unit="percent"),
        "op.pressure_balance": OperatorSpec("op.pressure_balance", "2.0.0", "dP minus dPu and dPl; constraint hypothesis from declared sensor semantics", ("dP", "dPu", "dPl"), unit="kgf_per_cm2", knowledge_source="Mendeley data dictionary; physical relation unvalidated"),
        "op.gas_ratio": OperatorSpec("op.gas_ratio", "2.0.0", "H2/CO2 concentration ratio", ("H2", "CO2"), unit="dimensionless", knowledge_source="derived ratio; predictive value unvalidated"),
        "op.oxygen_ratio": OperatorSpec("op.oxygen_ratio", "2.0.0", "Fo/(60*Fb), converting m3/h to m3/min", ("Fo", "Fb"), unit="dimensionless", knowledge_source="declared units; predictive value unvalidated"),
        "op.temperature_spread": OperatorSpec("op.temperature_spread", "2.0.0", "Across-sensor temperature range and mean", ("Tt1:Tt4", "Tp1:Tp10"), unit="degC", knowledge_source="sensor grouping hypothesis"),
    }
    mapping = {}
    for name in feature_names:
        if name.startswith("latest__"):
            op = "op.base_latest"; unit = _unit(descriptions.get(name.split("__", 1)[1], ""))
        elif name.startswith("mean6h__"):
            op = "op.base_mean6h"; unit = _unit(descriptions.get(name.split("__", 1)[1], ""))
        elif name == "sensor_age_minutes":
            op = "op.base_sensor_age"; unit = "minutes"
        elif name in ("last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h"):
            op = "op.base_label_history"; unit = "percent" if name in ("last_si", "si_mean_3") else ("minutes" if name.endswith("minutes") else "count")
        elif name in DYNAMIC_LABEL:
            op = "op.label_history"; unit = "percent_per_hour" if name == "si_trend_3" else "percent"
        elif name.startswith("lag") and "__" in name:
            op = "op.sensor_lag"; unit = _unit(descriptions.get(name.split("__", 1)[1], ""))
        elif name.startswith(("mean", "std")) and "__" in name:
            op = "op.sensor_window"; unit = _unit(descriptions.get(name.split("__", 1)[1], ""))
        elif name.startswith("diff") and "__" in name:
            op = "op.sensor_diff"; unit = _unit(descriptions.get(name.split("__", 1)[1], ""))
        elif name == "pressure_balance_residual": op, unit = "op.pressure_balance", "kgf_per_cm2"
        elif name == "gas_h2_co2_ratio": op, unit = "op.gas_ratio", "dimensionless"
        elif name == "oxygen_to_blast_ratio": op, unit = "op.oxygen_ratio", "dimensionless"
        elif name.startswith(("top_temperature", "peripheral_temperature")): op, unit = "op.temperature_spread", "degC"
        else:
            continue
        mapping[name] = {"operator": op, "unit": unit, "causal": True}
    return {"version": "2.0.0", "operators": {k: v.to_dict() for k, v in operators.items()}, "features": mapping}


def rank_features(frame: pd.DataFrame, names: list[str], target: str = "target", min_nonmissing: float = .8) -> list[dict[str, Any]]:
    """Training-only association ranking; not causal importance and never uses test labels."""
    y = frame[target].to_numpy(dtype=float)
    y_std = float(np.nanstd(y))
    rows = []
    for name in names:
        x = frame[name].to_numpy(dtype=float)
        finite = np.isfinite(x) & np.isfinite(y)
        coverage = float(finite.mean())
        if coverage < min_nonmissing or finite.sum() < 20 or np.nanstd(x) <= 1e-12 or y_std <= 1e-12:
            continue
        corr = float(np.corrcoef(x[finite], y[finite])[0, 1])
        if not np.isfinite(corr):
            continue
        blocks = np.array_split(np.arange(len(frame)), 4)
        block_corr = []
        for idx in blocks:
            xx, yy = x[idx], y[idx]
            mask = np.isfinite(xx) & np.isfinite(yy)
            if mask.sum() >= 10 and np.std(xx[mask]) > 1e-12 and np.std(yy[mask]) > 1e-12:
                block_corr.append(float(np.corrcoef(xx[mask], yy[mask])[0, 1]))
        rows.append({"feature": name, "abs_correlation": abs(corr), "correlation": corr, "coverage": coverage, "block_corr": block_corr, "block_sign_agreement": float(np.mean([np.sign(c) == np.sign(corr) for c in block_corr])) if block_corr else 0.0})
    return sorted(rows, key=lambda r: (-r["abs_correlation"], -r["block_sign_agreement"], r["feature"]))
