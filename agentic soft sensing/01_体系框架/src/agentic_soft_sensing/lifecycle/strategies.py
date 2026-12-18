import hashlib
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import SGDRegressor
from sklearn.preprocessing import StandardScaler

from ..adaptation.strategies import fit_ridge, predict
from .gate import OutputGate


def fit_candidate(history: pd.DataFrame, feature_names: list[str], alpha: float) -> Any:
    return fit_ridge(history[feature_names], history.target.to_numpy(), alpha)


def release_ends(frame: pd.DataFrame, lag: int) -> np.ndarray:
    releases = pd.to_datetime(frame.target_time).to_numpy(dtype="datetime64[ns]") + np.timedelta64(lag, "m")
    origins = pd.to_datetime(frame.origin_time).to_numpy(dtype="datetime64[ns]")
    return np.searchsorted(releases, origins, side="right")


def safe_array(pred: np.ndarray, fallback: np.ndarray, cfg: dict[str, Any]) -> tuple[np.ndarray, list[str], np.ndarray]:
    pred = np.asarray(pred, dtype=float).reshape(-1)
    fallback = np.asarray(fallback, dtype=float).reshape(-1)
    gate = OutputGate.validate(pred, len(fallback), (cfg["physical_min"], cfg["physical_max"]))
    if gate.accepted:
        return pred, [], np.zeros(len(fallback), dtype=bool)
    if len(pred) != len(fallback):
        return fallback.copy(), list(gate.reasons), np.ones(len(fallback), dtype=bool)
    invalid = ~np.isfinite(pred) | (pred < cfg["physical_min"]) | (pred > cfg["physical_max"])
    pred = pred.copy(); pred[invalid] = fallback[invalid]
    return pred, list(gate.reasons), invalid


def model_fingerprint(model: Any) -> str:
    if hasattr(model, "fingerprint"):
        return model.fingerprint()
    return hashlib.sha256(joblib.hash(model, hash_name="sha1").encode()).hexdigest()[:16]


class OnlineResidualModel:
    def __init__(self, base, train: pd.DataFrame, feature_names: list[str], cfg: dict[str, Any], seed: int):
        self.base = base
        self.feature_names = feature_names
        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True).fit(train[feature_names])
        self.scaler = StandardScaler().fit(self.imputer.transform(train[feature_names]))
        self.sgd = SGDRegressor(loss="squared_error", penalty="l2", alpha=cfg["online_alpha"], learning_rate="constant", eta0=cfg["online_eta0"], random_state=seed, shuffle=False)
        self.sgd.partial_fit(np.zeros((1, len(feature_names))), np.zeros(1))
        self.clip = cfg["online_residual_clip"]
        self.feature_clip = cfg.get("online_feature_clip", 5.0)
        self.update_residual_clip = cfg.get("online_update_residual_clip", self.clip)
        self.updates = 0
        self.labels_seen = 0
        self.correction_clip_count = 0
        self.feature_clip_count = 0
        self.residual_clip_count = 0

    def _transform(self, X: pd.DataFrame) -> np.ndarray:
        values = self.scaler.transform(self.imputer.transform(X[self.feature_names]))
        self.feature_clip_count += int((np.abs(values) > self.feature_clip).sum())
        return np.clip(values, -self.feature_clip, self.feature_clip)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        base = predict(self.base, X)
        raw = self.sgd.predict(self._transform(X))
        self.correction_clip_count += int((np.abs(raw) > self.clip).sum())
        correction = np.clip(raw, -self.clip, self.clip)
        return base + correction

    def update(self, X: pd.DataFrame, y: np.ndarray) -> None:
        if len(X) == 0:
            return
        residual = y - predict(self.base, X)
        self.residual_clip_count += int((np.abs(residual) > self.update_residual_clip).sum())
        residual = np.clip(residual, -self.update_residual_clip, self.update_residual_clip)
        self.sgd.partial_fit(self._transform(X), residual)
        self.updates += 1
        self.labels_seen += len(X)

    def fingerprint(self) -> str:
        payload = np.concatenate([np.asarray(self.sgd.coef_).reshape(-1), np.asarray(self.sgd.intercept_).reshape(-1)]).astype(float).tobytes()
        return hashlib.sha256(model_fingerprint(self.base).encode() + payload).hexdigest()[:16]


def input_quality(X: pd.DataFrame, feature_names: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    process = [name for name in feature_names if name.startswith(("latest__", "mean6h__"))]
    missing = float((~np.isfinite(X[process].to_numpy(dtype=float))).mean()) if process and len(X) else 0.0
    known = [name for name in ("last_si", "si_mean_3") if name in feature_names]
    violations = 0
    if known and len(X):
        values = X[known].to_numpy(dtype=float)
        violations = int(((values < cfg["physical_min"]) | (values > cfg["physical_max"]) | ~np.isfinite(values)).sum())
    return {"input_missing_fraction": missing, "input_physical_violations": violations}


def shadow_metrics(y: np.ndarray, current_pred: np.ndarray, candidate_pred: np.ndarray, interval_q: float | None, cfg: dict[str, Any]) -> dict[str, Any]:
    y = np.asarray(y, dtype=float).reshape(-1)
    def evaluate(pred):
        arr = np.asarray(pred, dtype=float).reshape(-1)
        if not len(y) or len(arr) != len(y) or not np.isfinite(arr).all() or not np.isfinite(y).all():
            return {"rmse": None, "unsafe_rate": None, "interval_coverage": None}
        error = np.abs(y - arr)
        return {"rmse": float(np.sqrt(np.mean(error ** 2))), "unsafe_rate": float((error > cfg["error_tolerance"]).mean()), "interval_coverage": float((error <= interval_q).mean()) if interval_q is not None else None}
    current = evaluate(current_pred); candidate = evaluate(candidate_pred)
    return {"rows": len(y), "current_rmse": current["rmse"], "candidate_rmse": candidate["rmse"], "current_unsafe_rate": current["unsafe_rate"], "candidate_unsafe_rate": candidate["unsafe_rate"], "candidate_interval_coverage": candidate["interval_coverage"], "current_interval_coverage": current["interval_coverage"]}
