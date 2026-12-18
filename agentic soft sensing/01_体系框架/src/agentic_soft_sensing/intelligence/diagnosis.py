from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class DiagnosisStats:
    means: dict[str, float]
    stds: dict[str, float]
    residual_threshold: float
    monitored_groups: list[str]
    residual_baseline: float = 0.0


def fit_diagnosis_stats(train: pd.DataFrame, groups: list[str], residual_threshold: float, monitored_groups: list[str] | None = None, residual_baseline: float = 0.0) -> DiagnosisStats:
    means = {group: float(train[f"latest__{group}"].mean()) for group in groups}
    stds = {group: max(float(train[f"latest__{group}"].std()), 1e-9) for group in groups}
    return DiagnosisStats(means, stds, residual_threshold, monitored_groups or groups, residual_baseline)


def inject_events(frame: pd.DataFrame, feature_names: list[str], groups: list[str], importance_order: list[str], stats: DiagnosisStats, cfg: dict[str, Any], seed: int, split_code: int) -> dict[str, Any]:
    n = len(frame)
    X = frame[feature_names].copy().reset_index(drop=True)
    y = frame.target.to_numpy(copy=True)
    truth = np.full(n, "normal", dtype=object)
    event_ids = np.full(n, -1, dtype=int)
    specs = []
    rng = np.random.default_rng(np.random.SeedSequence([seed, split_code, 404]))
    top = importance_order[:3]
    for event_index, (event_type, fraction) in enumerate(zip(cfg["diagnosis_event_types"], cfg["diagnosis_start_fractions"])):
        start = int(n * fraction) + int(rng.integers(-cfg["diagnosis_start_jitter_rows"], cfg["diagnosis_start_jitter_rows"] + 1))
        start = max(0, min(start, n - cfg["diagnosis_event_length_rows"]))
        end = start + cfg["diagnosis_event_length_rows"]
        if event_index and start < specs[-1]["end"]:
            raise ValueError("Diagnosis events overlap; adjust start fractions")
        affected = []
        if event_type == "sensor_bias":
            affected = [top[0]]
            for group in affected:
                std = stats.stds[group]
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] += cfg["diagnosis_bias_std"] * std
        elif event_type == "sensor_stuck":
            affected = [top[1]]
            for group in affected:
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] = stats.means[group]
        elif event_type == "covariate_shift":
            affected = top.copy()
            for group in affected:
                std = stats.stds[group]
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] += cfg["diagnosis_covariate_std"] * std
        elif event_type == "out_of_domain":
            affected = [top[2]]
            for group in affected:
                std = stats.stds[group]
                for prefix in ("latest__", "mean6h__"):
                    X.loc[start:end - 1, prefix + group] += cfg["diagnosis_ood_std"] * std
        elif event_type == "target_shift":
            y[start:end] += cfg["diagnosis_target_shift"]
        else:
            raise ValueError(f"Unknown diagnosis event: {event_type}")
        truth[start:end] = event_type
        event_ids[start:end] = event_index
        specs.append({"event_id": event_index, "type": event_type, "start": start, "end": end, "start_time": str(frame.target_time.iloc[start]), "end_time": str(frame.target_time.iloc[end - 1]), "groups": affected, "seed": seed, "split_code": split_code})
    return {"X": X, "y": y, "truth": truth, "event_ids": event_ids, "events": specs}


def causal_residual_signal(frame: pd.DataFrame, predictions: np.ndarray, y: np.ndarray, release_lag_minutes: int, cfg: dict[str, Any]) -> np.ndarray:
    origins = pd.to_datetime(frame.origin_time).to_numpy(dtype="datetime64[ns]")
    releases = pd.to_datetime(frame.target_time).to_numpy(dtype="datetime64[ns]") + np.timedelta64(release_lag_minutes, "m")
    residuals = np.asarray(y) - np.asarray(predictions)
    result = np.zeros(len(frame), dtype=float)
    alpha = cfg["diagnosis_residual_ewma_alpha"]
    window = cfg["diagnosis_residual_window"]
    for i, origin in enumerate(origins):
        end = int(np.searchsorted(releases, origin, side="right"))
        start = max(0, end - window)
        if end <= start:
            continue
        values = residuals[start:end]
        weights = (1 - alpha) ** np.arange(len(values) - 1, -1, -1)
        result[i] = float(np.sum(values * weights) / np.sum(weights))
    return result


def input_signals(X: pd.DataFrame, groups: list[str], stats: DiagnosisStats, cfg: dict[str, Any]) -> dict[str, np.ndarray]:
    n = len(X)
    z = np.zeros((n, len(groups)), dtype=float)
    stuck = np.zeros((n, len(groups)), dtype=bool)
    variance_ratio = np.ones((n, len(groups)), dtype=float)
    window = cfg["diagnosis_window_rows"]
    for gi, group in enumerate(groups):
        latest = X[f"latest__{group}"].to_numpy(dtype=float)
        mean6h = X[f"mean6h__{group}"].to_numpy(dtype=float)
        z[:, gi] = np.maximum(np.abs((latest - stats.means[group]) / stats.stds[group]), np.abs((mean6h - stats.means[group]) / stats.stds[group]))
        for i in range(n):
            start = max(0, i - window + 1)
            if i - start + 1 < max(3, window // 2):
                continue
            current_std = float(np.std(latest[start:i + 1]))
            ratio = current_std / stats.stds[group]
            variance_ratio[i, gi] = ratio
            if i >= 2 * window - 1:
                prior_std = float(np.std(latest[i - 2 * window + 1:i - window + 1]))
                drop = prior_std > stats.stds[group] * 0.10 and current_std < prior_std * 0.20
            else:
                drop = False
            stuck[i, gi] = group in stats.monitored_groups and ratio < cfg["diagnosis_stuck_variance_ratio"] and drop
    return {"z": z, "max_z": z.max(axis=1), "count_z3": (z > cfg["diagnosis_z_threshold"]).sum(axis=1), "count_z2": (z > cfg["diagnosis_z_threshold"] * 0.7).sum(axis=1), "stuck": stuck.any(axis=1), "stuck_group": np.argmax(stuck, axis=1), "variance_ratio": variance_ratio.min(axis=1)}


def _persistent(flag: np.ndarray, rows: int) -> np.ndarray:
    output = np.zeros(len(flag), dtype=bool)
    count = 0
    for i, value in enumerate(flag):
        count = count + 1 if value else 0
        output[i] = count >= rows
    return output


def diagnose(signals: dict[str, np.ndarray], residual: np.ndarray, stats: DiagnosisStats, cfg: dict[str, Any], method: str) -> tuple[np.ndarray, np.ndarray]:
    n = len(residual)
    pred = np.full(n, "normal", dtype=object)
    evidence = np.full(n, "", dtype=object)
    if method == "D0_none":
        return pred, evidence
    z = signals["max_z"]
    if method == "D1_zscore":
        take = z > cfg["diagnosis_z_threshold"]
        pred[take] = "sensor_bias"
        pred[take & (signals["count_z3"] >= 2)] = "covariate_shift"
        pred[z > cfg["diagnosis_ood_z_threshold"]] = "out_of_domain"
        evidence[take] = "zscore"
        return pred, evidence
    if method == "D2_rules":
        take = z > cfg["diagnosis_z_threshold"]
        pred[take] = "sensor_bias"
        evidence[take] = "zscore"
        multi = signals["count_z2"] >= 2
        pred[multi] = "covariate_shift"; evidence[multi] = "multi_group_zscore"
        pred[z > cfg["diagnosis_ood_z_threshold"]] = "out_of_domain"
        stuck = signals["stuck"] & (pred == "normal")
        pred[stuck] = "sensor_stuck"; evidence[stuck] = "rolling_variance"
        residual_flag = (np.abs(residual) > stats.residual_threshold) & (pred == "normal")
        pred[residual_flag] = "target_shift"; evidence[residual_flag] = "released_residual"
        return pred, evidence
    if method == "D3_agent_verified":
        ood = z > cfg["diagnosis_ood_z_threshold"]
        multi = _persistent(signals["count_z2"] >= 2, cfg["diagnosis_persistence_rows"])
        single = _persistent(z > cfg["diagnosis_z_threshold"], cfg["diagnosis_persistence_rows"])
        stuck = _persistent(signals["stuck"], cfg["diagnosis_persistence_rows"])
        residual_change = np.abs(residual - stats.residual_baseline)
        residual_flag = _persistent((np.abs(residual) > stats.residual_threshold) & (residual_change > stats.residual_threshold), cfg["diagnosis_persistence_rows"])
        pred[ood] = "out_of_domain"; evidence[ood] = "zscore_extreme"
        take = multi & ~ood
        pred[take] = "covariate_shift"; evidence[take] = "multi_group_zscore_persistent"
        take = single & ~ood & ~multi
        pred[take] = "sensor_bias"; evidence[take] = "zscore_persistent"
        take = stuck & (pred == "normal")
        pred[take] = "sensor_stuck"; evidence[take] = "rolling_variance_persistent"
        take = residual_flag & (pred == "normal")
        pred[take] = "target_shift"; evidence[take] = "released_residual_persistent"
        return pred, evidence
    raise ValueError(f"Unknown diagnosis method: {method}")


def diagnosis_metrics(truth: np.ndarray, pred: np.ndarray, event_ids: np.ndarray, events: list[dict[str, Any]], pre_window: int = 12) -> dict[str, Any]:
    anomaly = truth != "normal"
    detected = pred != "normal"
    tp = int((anomaly & detected).sum()); fp = int((~anomaly & detected).sum()); fn = int((anomaly & ~detected).sum()); tn = int((~anomaly & ~detected).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    type_correct = int(((truth != "normal") & (truth == pred)).sum())
    event_rows = []
    for event in events:
        take = event_ids == event["event_id"]
        positions = np.flatnonzero(take)
        detected_positions = positions[detected[take]]
        correct_positions = positions[pred[take] == event["type"]]
        pre_start = max(0, event["start"] - pre_window)
        pre_alarm = bool(detected[pre_start:event["start"]].any())
        pre_same_type = bool((pred[pre_start:event["start"]] == event["type"]).any())
        event_detected = bool(len(detected_positions)) and not pre_alarm
        correct_type = bool(len(correct_positions)) and not pre_same_type
        event_rows.append({"event_id": event["event_id"], "type": event["type"], "start": event["start"], "end": event["end"], "detected": event_detected, "correct_type": correct_type, "preexisting_alarm": pre_alarm, "preexisting_same_type": pre_same_type, "delay_rows": int(detected_positions[0] - event["start"]) if event_detected else None, "correct_type_delay_rows": int(correct_positions[0] - event["start"]) if correct_type else None})
    delays = [row["delay_rows"] for row in event_rows if row["delay_rows"] is not None]
    correct_delays = [row["correct_type_delay_rows"] for row in event_rows if row["correct_type_delay_rows"] is not None]
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1, "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0, "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0, "type_accuracy_on_anomaly": type_correct / int(anomaly.sum()) if anomaly.any() else 0.0, "event_detection_rate": float(np.mean([row["detected"] for row in event_rows])), "correct_type_event_rate": float(np.mean([row["correct_type"] for row in event_rows])), "mean_detection_delay_rows": float(np.mean(delays)) if delays else None, "mean_correct_type_delay_rows": float(np.mean(correct_delays)) if correct_delays else None, "events": event_rows}
