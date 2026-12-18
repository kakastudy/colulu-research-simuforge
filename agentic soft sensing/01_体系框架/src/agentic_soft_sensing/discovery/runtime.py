"""Controlled E5/E7 runtime routing and causal rollback benchmark."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from ..evaluation.metrics import metrics


def _ar1(n: int, rng: np.random.Generator, rho: float = .82) -> np.ndarray:
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = rho * x[i - 1] + rng.normal(0, .5)
    return x


def simulate_runtime(n: int = 900, seed: int = 42, label_delay: int = 3) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    x = _ar1(n, rng)
    lag3 = np.r_[np.full(3, np.nan), x[:-3]]
    y = .75 * lag3 + rng.normal(0, .08, n)
    event_start, event_end = int(n * .55), int(n * .75)
    y[event_start:event_end] += 1.1
    frame = pd.DataFrame({"x": lag3, "target": y})
    train = frame.iloc[10:300].dropna()
    model = Ridge(alpha=1).fit(train[["x"]], train.target)
    stable = model.predict(frame[["x"]].fillna(0))
    residual = np.zeros(n); online = stable.copy(); gated = stable.copy(); candidate = stable.copy(); candidate[event_start:] += .8
    detected = np.zeros(n, dtype=bool); rollback = np.zeros(n, dtype=bool); active = True; last_release = -1
    rolling = []
    for i in range(n):
        released = i - label_delay
        if released >= 0 and np.isfinite(y[released]):
            residual[i] = y[released] - stable[released]
            last_release = released
        else:
            residual[i] = residual[i - 1] if i else 0
        rolling.append(residual[i])
        if len(rolling) > 12:
            rolling.pop(0)
        signal = float(np.mean(rolling)) if rolling else 0.0
        if i >= 300:
            online[i] = stable[i] + .8 * signal
        if i >= 300 and abs(signal) > .35 and len(rolling) >= 8:
            detected[i] = True
        if active and i >= event_start and i >= 300 and len(rolling) >= 8 and abs(signal) > .45:
            active = False; rollback[i] = True
        gated[i] = candidate[i] if active else stable[i]
    truth = np.zeros(n, dtype=bool); truth[event_start:event_end] = True
    tp = int((truth & detected).sum()); fp = int((~truth & detected).sum()); fn = int((truth & ~detected).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0; recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    first = int(np.where(detected & truth)[0][0]) if np.any(detected & truth) else None
    rollback_at = int(np.where(rollback)[0][0]) if rollback.any() else None
    return {"seed": seed, "label_delay_rows": label_delay, "event_start": event_start, "event_end": event_end, "metrics": {"static": metrics(y[300:], stable[300:]), "online_residual": metrics(y[300:], online[300:]), "gated": metrics(y[300:], gated[300:])}, "event": {"precision": precision, "recall": recall, "f1": f1, "detection_delay_rows": first - event_start if first is not None else None, "rollback_at": rollback_at, "rollback_success": bool(rollback_at is not None and rollback_at >= event_start and np.allclose(gated[rollback_at:], stable[rollback_at:]))}, "scope": "synthetic controlled event; not field drift or deployment safety"}


def simulate_routing(n: int = 1200, seed: int = 42) -> dict[str, Any]:
    """Controlled observable-regime routing; regime signal is synthetic, not field truth."""
    rng = np.random.default_rng(seed); x = _ar1(n, rng); lag3 = np.r_[np.full(3, np.nan), x[:-3]]
    regime = (np.arange(n) // 150) % 3
    coef = np.array([.35, .8, 1.15]); offset = np.array([-.3, .1, .5])
    y = coef[regime] * lag3 + offset[regime] + rng.normal(0, .08, n)
    frame = pd.DataFrame({"x": lag3, "target": y, "regime": regime})
    train_end = min(720, int(n * .60))
    train = frame.iloc[10:train_end].dropna(); test = frame.iloc[train_end:].dropna()
    if len(test) == 0 or any(len(train[train.regime == r]) < 2 for r in (0, 1, 2)):
        raise ValueError("routing simulation requires enough rows for all regimes and a test period")
    global_model = Ridge(alpha=1).fit(train[["x"]], train.target)
    models = {r: Ridge(alpha=1).fit(train[train.regime == r][["x"]], train[train.regime == r].target) for r in (0, 1, 2)}
    oracle = np.empty(len(test)); routed = np.empty(len(test))
    noisy_signal = np.clip(np.rint(test.regime.to_numpy() + rng.normal(0, .18, len(test))), 0, 2).astype(int)
    for r in (0, 1, 2):
        oracle_mask = test.regime.to_numpy() == r; routed_mask = noisy_signal == r
        if oracle_mask.any(): oracle[oracle_mask] = models[r].predict(test.loc[oracle_mask, ["x"]])
        if routed_mask.any(): routed[routed_mask] = models[r].predict(test.loc[routed_mask, ["x"]])
    return {"seed": seed, "scope": "synthetic observable regime signal; not field regime labels", "metrics": {"global": metrics(test.target.to_numpy(), global_model.predict(test[["x"]])), "fixed_multimodel_oracle": metrics(test.target.to_numpy(), oracle), "dynamic_router": metrics(test.target.to_numpy(), routed)}, "routing_accuracy": float(np.mean(noisy_signal == test.regime.to_numpy()))}
