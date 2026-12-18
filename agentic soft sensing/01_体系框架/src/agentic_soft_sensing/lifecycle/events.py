from typing import Any

import numpy as np
import pandas as pd

from ..intelligence.diagnosis import DiagnosisStats


def inject_lifecycle_events(frame: pd.DataFrame, feature_names: list[str], groups: list[str], importance_order: list[str], stats: DiagnosisStats, cfg: dict[str, Any], seed: int) -> dict[str, Any]:
    n = len(frame)
    X = frame[feature_names].copy().reset_index(drop=True)
    y = frame.target.to_numpy(copy=True)
    truth = np.full(n, "normal", dtype=object)
    event_ids = np.full(n, -1, dtype=int)
    specs = []
    rng = np.random.default_rng(np.random.SeedSequence([seed, 505]))
    if len(groups) < 3 or len(importance_order) < 3:
        raise ValueError("Lifecycle events require at least three process groups")
    if len(cfg["event_types"]) != len(cfg["event_start_fractions"]):
        raise ValueError("Lifecycle event types and start fractions must align")
    if cfg["event_length_rows"] > n:
        raise ValueError("Lifecycle event length exceeds timeline")
    top = importance_order[:8]
    for event_index, (event_type, fraction) in enumerate(zip(cfg["event_types"], cfg["event_start_fractions"])):
        start = int(n * fraction) + int(rng.integers(-cfg["event_start_jitter_rows"], cfg["event_start_jitter_rows"] + 1))
        start = max(0, min(start, n - cfg["event_length_rows"])); end = start + cfg["event_length_rows"]
        if event_index and start < specs[-1]["end"]:
            raise ValueError("Lifecycle events overlap; adjust start fractions or event length")
        affected = []
        if event_type == "covariate_shift":
            affected = top[:3]
            for group in affected:
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] += cfg["covariate_std"] * stats.stds[group]
        elif event_type == "target_shift":
            y[start:end] += cfg["target_shift"]
        elif event_type == "concept_shift":
            affected = [top[0]]
            z = (X.loc[start:end - 1, f"latest__{top[0]}"].to_numpy() - stats.means[top[0]]) / stats.stds[top[0]]
            y[start:end] += cfg["concept_shift_coefficient"] * np.nan_to_num(z, nan=0.0)
        elif event_type == "sensor_bias":
            affected = [top[1]]
            for prefix in ("latest__", "mean6h__"):
                X.loc[start:end - 1, prefix + top[1]] += cfg["sensor_bias_std"] * stats.stds[top[1]]
        elif event_type == "input_quality":
            k = max(1, int(np.floor(len(groups) * cfg["input_quality_fraction"] + .5)))
            affected = importance_order[:k]
            for group in affected:
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] = np.nan
        elif event_type == "sustained_error":
            y[start:end] += cfg["sustained_error_start"] + cfg["sustained_error_slope"] * np.arange(end - start)
        else:
            raise ValueError(f"Unknown lifecycle event: {event_type}")
        truth[start:end] = event_type; event_ids[start:end] = event_index
        specs.append({"event_id": event_index, "type": event_type, "start": start, "end": end, "start_time": str(frame.target_time.iloc[start]), "end_time": str(frame.target_time.iloc[end - 1]), "groups": affected})
    y = np.clip(y, cfg["physical_min"], cfg["physical_max"])
    return {"X": X, "y": y, "truth": truth, "event_ids": event_ids, "events": specs}


def propagate_label_history(history: pd.DataFrame, test: pd.DataFrame, X: pd.DataFrame, y: np.ndarray, release_lag_minutes: int) -> pd.DataFrame:
    """Rebuild released-label features after controlled target interventions; never reads future labels."""
    result = X.copy().reset_index(drop=True)
    target_times = np.concatenate([pd.to_datetime(history.target_time).to_numpy(dtype="datetime64[ns]"), pd.to_datetime(test.target_time).to_numpy(dtype="datetime64[ns]")])
    values = np.concatenate([history.target.to_numpy(dtype=float), np.asarray(y, dtype=float)])
    releases = target_times + np.timedelta64(release_lag_minutes, "m")
    origins = pd.to_datetime(test.origin_time).to_numpy(dtype="datetime64[ns]")
    if np.any(np.diff(target_times).astype("timedelta64[ns]").astype(np.int64) < 0):
        raise ValueError("Label history must be chronological")
    for i, origin in enumerate(origins):
        end = int(np.searchsorted(releases, origin, side="right"))
        if end == 0:
            continue
        recent = values[max(0, end - 3):end]
        recent_24_start = int(np.searchsorted(releases, origin - np.timedelta64(24, "h"), side="left"))
        result.at[i, "last_si"] = values[end - 1]
        result.at[i, "si_mean_3"] = float(np.mean(recent))
        result.at[i, "si_age_minutes"] = float((origin - target_times[end - 1]) / np.timedelta64(1, "m"))
        result.at[i, "released_label_count_24h"] = float(end - recent_24_start)
    return result


def drift_signal(X: pd.DataFrame, groups: list[str], stats: DiagnosisStats, residual: np.ndarray, cfg: dict[str, Any]) -> dict[str, np.ndarray]:
    n = len(X)
    z = np.zeros((n, len(groups)), dtype=float)
    missing = np.zeros((n, len(groups)), dtype=bool)
    for gi, group in enumerate(groups):
        latest = X[f"latest__{group}"].to_numpy(dtype=float)
        mean6h = X[f"mean6h__{group}"].to_numpy(dtype=float)
        missing[:, gi] = ~np.isfinite(latest) | ~np.isfinite(mean6h)
        z[:, gi] = np.fmax(np.abs((latest - stats.means[group]) / stats.stds[group]), np.abs((mean6h - stats.means[group]) / stats.stds[group]))
    z = np.nan_to_num(z, nan=0.0)
    max_z = z.max(axis=1)
    missing_fraction = missing.mean(axis=1)
    z_flag = max_z > cfg["drift_z_threshold"]
    missing_flag = missing_fraction > cfg["drift_missing_fraction"]
    residual_flag = np.abs(residual) > stats.residual_threshold
    raw = z_flag | missing_flag | residual_flag
    def persistent_flag(flag):
        output = np.zeros(n, dtype=bool); count = 0
        for i, value in enumerate(flag):
            count = count + 1 if value else 0
            output[i] = count >= cfg["drift_persistence_rows"]
        return output
    return {"max_z": max_z, "missing_fraction": missing_fraction, "residual": residual, "z_flag": z_flag, "missing_flag": missing_flag, "residual_flag": residual_flag, "persistent_z": persistent_flag(z_flag), "persistent_missing": persistent_flag(missing_flag), "persistent_residual": persistent_flag(residual_flag), "raw": raw, "persistent": persistent_flag(raw)}


def drift_metrics(flag: np.ndarray, truth: np.ndarray, events: list[dict[str, Any]], pre_window: int = 12, signals: dict[str, np.ndarray] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    anomaly = truth != "normal"
    tp = int((anomaly & flag).sum()); fp = int((~anomaly & flag).sum()); fn = int((anomaly & ~flag).sum()); tn = int((~anomaly & ~flag).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    rows = []
    for event in events:
        positions = np.flatnonzero(flag[event["start"]:event["end"]])
        pre_start = max(0, event["start"] - pre_window)
        preexisting = bool(flag[pre_start:event["start"]].any())
        detected = bool(len(positions)) and not preexisting
        signal_name = {"covariate_shift": "persistent_z", "sensor_bias": "persistent_z", "input_quality": "persistent_missing", "target_shift": "persistent_residual", "concept_shift": "persistent_residual", "sustained_error": "persistent_residual"}.get(event["type"])
        specific = signals.get(signal_name) if signals is not None and signal_name else None
        specific_positions = np.flatnonzero(specific[event["start"]:event["end"]]) if specific is not None else np.array([], dtype=int)
        specific_preexisting = bool(specific[pre_start:event["start"]].any()) if specific is not None else None
        specific_detected = bool(len(specific_positions)) and not specific_preexisting if specific is not None else None
        rows.append({"event_id": event["event_id"], "type": event["type"], "start": event["start"], "end": event["end"], "start_time": event["start_time"], "end_time": event["end_time"], "groups": event["groups"], "preexisting_alarm": preexisting, "detected": detected, "delay_rows": int(positions[0]) if detected else None, "specific_signal": signal_name, "specific_preexisting_alarm": specific_preexisting, "specific_detected": specific_detected, "specific_delay_rows": int(specific_positions[0]) if specific_detected else None})
    delays = [row["delay_rows"] for row in rows if row["delay_rows"] is not None]
    specific_delays = [row["specific_delay_rows"] for row in rows if row["specific_delay_rows"] is not None]
    specific_rates = [row["specific_detected"] for row in rows if row["specific_detected"] is not None]
    result = {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1, "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0, "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0, "mean_detection_delay_rows": float(np.mean(delays)) if delays else None, "event_detection_rate": float(np.mean([row["detected"] for row in rows])) if rows else None, "specific_event_detection_rate": float(np.mean(specific_rates)) if specific_rates else None, "mean_specific_detection_delay_rows": float(np.mean(specific_delays)) if specific_delays else None}
    return result, rows
