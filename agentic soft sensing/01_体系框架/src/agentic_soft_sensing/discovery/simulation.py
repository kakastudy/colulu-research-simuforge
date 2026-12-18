"""Known-truth simulation benchmarks for E1/E4/E8; no industrial truth is implied."""

from typing import Any

import numpy as np
import pandas as pd


SCENARIOS = ("clean", "lag_hidden", "missing_sensor", "sensor_noise", "label_noise", "time_misalignment", "latent_unobserved", "regime_change")


def _ar1(n: int, rng: np.random.Generator, rho: float = .82, scale: float = .55) -> np.ndarray:
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = rho * x[i - 1] + rng.normal(0, scale)
    return x


def _lag(x: np.ndarray, lag: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if lag == 0:
        return x.copy()
    out[lag:] = x[:-lag]
    return out


def simulate_known_truth(n: int = 1400, seed: int = 42, scenario: str = "clean", declared_lag: int = 3) -> dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown simulation scenario: {scenario}")
    rng = np.random.default_rng(seed)
    x = _ar1(n, rng)
    latent = _ar1(n, rng, rho=.92, scale=.7)
    base = .72 * _lag(x, declared_lag) + .22 * _lag(x, 6) + rng.normal(0, .08, n)
    y = base.copy()
    observed = x.copy()
    if scenario == "sensor_noise":
        observed += rng.normal(0, .85, n)
    if scenario == "missing_sensor":
        observed[rng.random(n) < .35] = np.nan
    if scenario == "label_noise":
        y += rng.normal(0, .9, n)
    if scenario == "time_misalignment":
        y = np.roll(base, -3)
        y[-3:] = np.nan
    if scenario == "latent_unobserved":
        y += 1.5 * latent
    if scenario == "regime_change":
        y[int(n * .62):] += 1.6
    frame = pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=n, freq="h"), "target": y, "x_current": observed})
    for lag in range(1, 9):
        frame[f"x_lag{lag}"] = _lag(observed, lag)
    frame["x_lag0"] = observed
    frame["split"] = "train"
    frame.loc[int(n * .60):int(n * .80) - 1, "split"] = "validation"
    frame.loc[int(n * .80):, "split"] = "test"
    available = ["x_current", "x_lag3", "x_lag6"]
    if scenario == "lag_hidden":
        available = ["x_current"]
    truth = {"scenario": scenario, "declared_lag": declared_lag, "equation": "0.72*x[t-3] + 0.22*x[t-6] + noise", "known_cause": {"clean": "none", "lag_hidden": "lag_information_gap", "missing_sensor": "missing_sensor", "sensor_noise": "sensor_noise", "label_noise": "label_noise", "time_misalignment": "time_misalignment", "latent_unobserved": "unexplained_residual_possible_latent", "regime_change": "regime_change"}[scenario], "available_features": available}
    return {"frame": frame, "available_features": available, "truth": truth}


def simulate_process(n: int = 1400, seed: int = 42) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    x1 = _ar1(n, rng, rho=.78, scale=.6)
    x2 = _ar1(n, rng, rho=.72, scale=.6)
    relation = x1 + x2
    y = .65 * _lag(relation, 3) + .20 * _lag(relation, 6) + rng.normal(0, .08, n)
    frame = pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=n, freq="h"), "target": y, "x1": x1, "x2": x2, "x1_lag3": _lag(x1, 3), "x2_lag3": _lag(x2, 3), "x1_lag6": _lag(x1, 6), "x2_lag6": _lag(x2, 6), "relation_lag3": _lag(relation, 3), "relation_lag6": _lag(relation, 6)})
    frame["split"] = "train"; frame.loc[int(n * .60):int(n * .80) - 1, "split"] = "validation"; frame.loc[int(n * .80):, "split"] = "test"
    return {"frame": frame, "truth": {"relation": "x1+x2", "equation": "0.65*(x1+x2)[t-3]+0.20*(x1+x2)[t-6]+noise", "causal": True, "scope": "synthetic_only"}}
