"""Predictability diagnostics; training/validation evidence only."""

from typing import Any

import numpy as np
import pandas as pd

from .contracts import Hypothesis
from .features import DYNAMIC_LABEL, PROCESS_FEATURES, feature_groups, rank_features


def _corr(a, b) -> float | None:
    a = np.asarray(a, dtype=float); b = np.asarray(b, dtype=float)
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 10 or np.std(a[mask]) <= 1e-12 or np.std(b[mask]) <= 1e-12:
        return None
    return float(np.corrcoef(a[mask], b[mask])[0, 1])


def _autocorr(values: np.ndarray, lag: int) -> float | None:
    if len(values) <= lag + 5:
        return None
    return _corr(values[lag:], values[:-lag])


def _noise_ratio(values: np.ndarray) -> float | None:
    values = np.asarray(values, dtype=float)
    if np.isfinite(values).sum() < 10:
        return None
    series = pd.Series(values).interpolate(limit_direction="both").to_numpy()
    sd = float(np.std(series))
    return float(np.std(np.diff(series)) / sd) if sd > 1e-12 else None


def diagnose_real(train: pd.DataFrame, validation: pd.DataFrame, base_names: list[str], dynamic_names: list[str], baseline_validation: np.ndarray | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or {}
    dev = pd.concat([train, validation], ignore_index=True)
    all_names = list(dict.fromkeys([*base_names, *dynamic_names]))
    target = dev["target"].to_numpy(dtype=float)
    missing = {name: float(dev[name].isna().mean()) for name in all_names if name in dev}
    constants = [name for name in all_names if name in dev and dev[name].nunique(dropna=True) <= 1]
    ranks = rank_features(train, dynamic_names, min_nonmissing=float(cfg.get("min_nonmissing", .8)))
    groups = feature_groups(dynamic_names)
    group_best = {group: [r for r in ranks if r["feature"] in names][:5] for group, names in groups.items()}
    intervals = dev["target_time"].sort_values().diff().dt.total_seconds().dropna() / 60
    residual = None if baseline_validation is None else validation["target"].to_numpy(dtype=float) - np.asarray(baseline_validation, dtype=float)
    residual_ac = {str(lag): _autocorr(residual, lag) for lag in (1, 3, 6, 12)} if residual is not None else {}
    target_ac = {str(lag): _autocorr(target, lag) for lag in (1, 3, 6, 12)}
    base_ranks = rank_features(train, base_names, min_nonmissing=float(cfg.get("min_nonmissing", .8)))
    best_base = max((r["abs_correlation"] for r in base_ranks), default=0.0)
    lag_best = max((r["abs_correlation"] for r in group_best["sensor_lag"]), default=0.0)
    rolling_best = max((r["abs_correlation"] for r in group_best["sensor_rolling"]), default=0.0)
    label_best = max((r["abs_correlation"] for r in group_best["label_history"]), default=0.0)
    process_best = max((r["abs_correlation"] for r in group_best["process"]), default=0.0)
    residual_lag1 = abs(residual_ac.get("1") or 0.0)
    hypotheses = []
    if residual_lag1 >= .10 or label_best >= .20:
        hypotheses.append(Hypothesis("H_label_dynamics", "Released-label dynamics or residual persistence may carry information", ("label_history",), ("ridge", "pls"), {"residual_lag1": residual_ac.get("1"), "best_label_correlation": label_best}))
    if lag_best > best_base + .01 or lag_best >= .20:
        hypotheses.append(Hypothesis("H_sensor_lag", "Process lags may improve information beyond latest values", ("sensor_lag",), ("ridge", "pls", "extra_trees"), {"best_base_correlation": best_base, "best_lag_correlation": lag_best}))
    if rolling_best > best_base + .01 or rolling_best >= .20:
        hypotheses.append(Hypothesis("H_sensor_rolling", "Trailing statistics or differences may capture process dynamics", ("sensor_rolling",), ("ridge", "extra_trees"), {"best_base_correlation": best_base, "best_rolling_correlation": rolling_best}))
    if process_best >= .10 or ("pressure_balance_residual" in dev and float(dev["pressure_balance_residual"].abs().median()) > float(cfg.get("pressure_balance_tolerance", .05))):
        hypotheses.append(Hypothesis("H_process_knowledge", "Declared process relations and grouped temperatures are testable hypotheses", ("process",), ("ridge", "hist_gradient"), {"best_process_correlation": process_best}))
    if not hypotheses:
        hypotheses.append(Hypothesis("H_keep_baseline", "No strong train/validation signal for dynamic features", (), ("pls", "ridge"), {"best_base_correlation": best_base}))
    warnings = []
    if max(missing.values(), default=0) > .20:
        warnings.append("high_missingness_in_at_least_one_feature")
    if residual_lag1 >= .15:
        warnings.append("residual_temporal_structure")
    if len(intervals) and float(intervals.quantile(.95)) > 2 * max(float(intervals.median()), 1):
        warnings.append("irregular_label_intervals")
    if len(constants):
        warnings.append("constant_features")
    blocks = []
    for i, idx in enumerate(np.array_split(np.arange(len(dev)), 4)):
        part = dev.iloc[idx]
        blocks.append({"block": i, "rows": len(part), "target_mean": float(part.target.mean()), "target_std": float(part.target.std()), "start": str(part.target_time.min()), "end": str(part.target_time.max())})
    return {
        "scope": "train_validation_only", "rows": len(dev), "contract_valid": bool(len(dev) >= 100 and np.isfinite(target).sum() >= 100 and len(all_names) > 0),
        "target": {"n_finite": int(np.isfinite(target).sum()), "mean": float(np.nanmean(target)), "std": float(np.nanstd(target)), "interval_median_minutes": float(intervals.median()) if len(intervals) else None, "interval_p95_minutes": float(intervals.quantile(.95)) if len(intervals) else None, "autocorrelation": target_ac},
        "inputs": {"missing_fraction": missing, "top_missing": sorted(missing.items(), key=lambda x: -x[1])[:10], "constant_features": constants},
        "residual": {"autocorrelation": residual_ac, "validation_rmse": float(np.sqrt(np.mean(residual ** 2))) if residual is not None else None},
        "feature_information": {"base_top": base_ranks[:12], "dynamic_top": ranks[:20], "group_best": group_best},
        "blocks": blocks, "warnings": warnings, "hypotheses": [h.to_dict() for h in hypotheses],
        "interpretation": "Associations and residual structure are hypotheses, not causal diagnosis; test labels were not accessed.",
    }


def diagnose_synthetic(frame: pd.DataFrame, available_features: list[str], declared_lag: int = 3) -> dict[str, Any]:
    """Known-truth benchmark diagnostics; truth labels are not passed to this function."""
    x = frame["x_current"].to_numpy(dtype=float)
    y = frame["target"].to_numpy(dtype=float)
    missing = float(np.mean(~np.isfinite(x)))
    sensor_noise = _noise_ratio(x)
    target_noise = _noise_ratio(y)
    lag_corr = {}
    for lag in range(0, 9):
        if f"x_lag{lag}" in frame:
            lag_corr[lag] = _corr(frame[f"x_lag{lag}"], y)
    best_lag = max(lag_corr, key=lambda k: abs(lag_corr[k] or 0)) if lag_corr else None
    current_corr = abs(lag_corr.get(0) or 0)
    expected_corr = abs(lag_corr.get(declared_lag) or 0)
    causes = []
    if missing > .15:
        causes.append("missing_sensor")
    if sensor_noise is not None and sensor_noise > .95:
        causes.append("sensor_noise")
    if target_noise is not None and target_noise > 1.05 and (sensor_noise is None or sensor_noise <= .95):
        causes.append("label_noise")
    if best_lag is not None and best_lag != declared_lag and abs(lag_corr.get(best_lag) or 0) > expected_corr + .10:
        causes.append("time_misalignment")
    if f"x_lag{declared_lag}" not in available_features and expected_corr > current_corr + .12 and "time_misalignment" not in causes:
        causes.append("lag_information_gap")
    if len(causes) == 0 and expected_corr < .35:
        causes.append("unexplained_residual_possible_latent")
    if len(causes) == 0 and len(frame) >= 200:
        chunks = np.array_split(y, 4)
        means = [float(np.nanmean(chunk)) for chunk in chunks]
        if max(means) - min(means) > 1.2:
            causes.append("regime_change")
    return {"primary_cause": causes[0] if causes else "none", "causes": causes, "missing_fraction": missing, "sensor_noise_ratio": sensor_noise, "target_noise_ratio": target_noise, "best_lag": best_lag, "lag_correlations": {str(k): v for k, v in lag_corr.items()}, "declared_lag": declared_lag, "expected_lag_available": f"x_lag{declared_lag}" in available_features}


def diagnose_rule(frame: pd.DataFrame, available_features: list[str], declared_lag: int = 3) -> dict[str, Any]:
    """Fixed quality/schema rule baseline; it does not use correlation-based hypotheses."""
    x = frame["x_current"].to_numpy(dtype=float); y = frame["target"].to_numpy(dtype=float)
    missing = float(np.mean(~np.isfinite(x))); sensor_noise = _noise_ratio(x); target_noise = _noise_ratio(y)
    if missing > .20:
        cause = "missing_sensor"
    elif sensor_noise is not None and sensor_noise > .95:
        cause = "sensor_noise"
    elif target_noise is not None and target_noise > 1.15:
        cause = "label_noise"
    elif f"x_lag{declared_lag}" not in available_features:
        cause = "lag_information_gap"
    else:
        cause = "none"
    return {"primary_cause": cause, "causes": [cause] if cause != "none" else [], "method": "fixed_rules", "missing_fraction": missing, "sensor_noise_ratio": sensor_noise, "target_noise_ratio": target_noise}


def diagnose_statistical(frame: pd.DataFrame, available_features: list[str], declared_lag: int = 3) -> dict[str, Any]:
    """Statistical comparator; no schema/availability rule is allowed to override evidence."""
    y = frame["target"].to_numpy(dtype=float); x = frame["x_current"].to_numpy(dtype=float)
    lag_corr = {lag: _corr(frame[f"x_lag{lag}"], y) for lag in range(9) if f"x_lag{lag}" in frame}
    best_lag = max(lag_corr, key=lambda k: abs(lag_corr[k] or 0)) if lag_corr else None
    expected = abs(lag_corr.get(declared_lag) or 0); current = abs(lag_corr.get(0) or 0)
    if best_lag is not None and best_lag != declared_lag and abs(lag_corr.get(best_lag) or 0) > expected + .10:
        cause = "time_misalignment"
    elif expected < .35:
        cause = "unexplained_residual_possible_latent"
    elif len(y) >= 200 and np.nanmax([np.nanmean(c) for c in np.array_split(y, 4)]) - np.nanmin([np.nanmean(c) for c in np.array_split(y, 4)]) > 1.2:
        cause = "regime_change"
    elif expected > current + .12 and f"x_lag{declared_lag}" not in available_features:
        cause = "lag_information_gap"
    else:
        cause = "none"
    return {"primary_cause": cause, "causes": [cause] if cause != "none" else [], "method": "statistical", "best_lag": best_lag, "expected_lag_correlation": expected, "current_correlation": current}
