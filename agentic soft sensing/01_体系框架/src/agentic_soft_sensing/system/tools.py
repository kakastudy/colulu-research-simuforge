import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..lifecycle.admission import AdmissionEvidence, AdmissionGate
from .contracts import DomainContract, Scenario


class ToolFailure(RuntimeError):
    pass


@dataclass
class SyntheticData:
    train_X: pd.DataFrame
    train_y: np.ndarray
    validation_X: pd.DataFrame
    validation_y: np.ndarray
    shadow_X: pd.DataFrame
    shadow_y: np.ndarray | None
    test_X: pd.DataFrame
    test_y: np.ndarray
    times: dict[str, pd.DatetimeIndex]


class OffsetModel:
    def __init__(self, model, offset: float = 0.0, bounds: tuple[float, float] | None = None):
        self.model = model
        self.offset = float(offset)
        self.bounds = bounds

    def predict(self, X):
        values = np.asarray(self.model.predict(X)) + self.offset
        return np.clip(values, *self.bounds) if self.bounds is not None else values


def _model() -> Pipeline:
    return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("ridge", Ridge(alpha=1.0))])


def synthetic_data(domain: DomainContract, domain_cfg: dict[str, Any], scenario: Scenario, data_cfg: dict[str, Any], policy: dict[str, Any], seed: int) -> SyntheticData:
    rng = np.random.default_rng(seed)
    sizes = [int(data_cfg[key]) for key in ("train_rows", "validation_rows", "shadow_rows", "test_rows")]
    n = sum(sizes); feature_n = len(domain.feature_names)
    X = rng.normal(size=(n, feature_n))
    frame = pd.DataFrame(X, columns=domain.feature_names)
    y = frame.to_numpy() @ np.asarray(domain_cfg["coefficients"], dtype=float) + float(domain_cfg["intercept"]) + rng.normal(0, float(domain_cfg["noise"]), n)
    train_end = sizes[0]; validation_end = train_end + sizes[1]; shadow_end = validation_end + sizes[2]
    if scenario.drift:
        y[train_end:] += float(policy["drift_shift"])
    if scenario.post_deploy_reversion:
        y[shadow_end:] -= float(policy["drift_shift"])
    if scenario.missing == "critical":
        frame.loc[validation_end:, domain.critical_features[0]] = np.nan
    elif scenario.missing == "noncritical":
        feature = next(name for name in reversed(domain.feature_names) if name not in domain.critical_features)
        frame.loc[validation_end:, feature] = np.nan
    times = pd.date_range("2024-01-01", periods=n, freq=f"{int(data_cfg['time_step_minutes'])}min", tz="UTC")
    shadow_rows = min(scenario.shadow_rows if scenario.shadow_rows is not None else sizes[2], sizes[2])
    shadow_X = frame.iloc[validation_end:validation_end + shadow_rows].reset_index(drop=True)
    shadow_y = y[validation_end:validation_end + shadow_rows].copy() if scenario.shadow_labels_available else None
    return SyntheticData(frame.iloc[:train_end].reset_index(drop=True), y[:train_end].copy(), frame.iloc[train_end:validation_end].reset_index(drop=True), y[train_end:validation_end].copy(), shadow_X, shadow_y, frame.iloc[shadow_end:].reset_index(drop=True), y[shadow_end:].copy(), {"train": times[:train_end], "validation": times[train_end:validation_end], "shadow": times[validation_end:validation_end + shadow_rows], "test": times[shadow_end:]})


class NumericalTools:
    direct_stable_prediction = True
    synthetic_capability_required = True
    def __init__(self, domain: DomainContract, scenario: Scenario, data: SyntheticData, policy: dict[str, Any]):
        self.domain = domain; self.scenario = scenario; self.data = data; self.policy = policy
        self.calls: list[dict[str, Any]] = []; self.capability_enabled = True; self.feature_knowledge = True; self.adaptation_mode = "median"
        self._prepared = {}; self._knn = None
        self.stable = OffsetModel(_model().fit(data.train_X, data.train_y), 0.0, domain.physical_bounds)
        self.candidate = None
        self.interval_q = float(np.quantile(np.abs(data.train_y - self.stable.predict(data.train_X)), float(policy["interval_confidence"]), method="higher"))

    def _call(self, operator: str, fn):
        start = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:
            self.calls.append({"operator": operator, "success": False, "elapsed_seconds": time.perf_counter() - start, "error": f"{type(exc).__name__}: {exc}"})
            raise
        self.calls.append({"operator": operator, "success": True, "elapsed_seconds": time.perf_counter() - start})
        return value

    def diagnose(self) -> dict[str, Any]:
        def run():
            residual = self.data.validation_y - self.stable.predict(self.data.validation_X)
            return {"validation_residual_mean": float(np.mean(residual)), "validation_residual_rmse": float(np.sqrt(np.mean(residual ** 2))), "drift": bool(abs(np.mean(residual)) > self.policy["diagnosis_threshold"])}
        return self._call("op.residual_monitor", run)

    def adapt(self) -> dict[str, Any]:
        critical = [name for name in self.domain.critical_features if name in self.data.shadow_X and bool(self.data.shadow_X[name].isna().all())]
        missing = {name: float(self.data.shadow_X[name].isna().mean()) for name in self.domain.feature_names if self.data.shadow_X[name].isna().any()}
        if critical:
            return {"action": "abstain", "evidence": {"critical_missing": critical, "missing_fraction_by_feature": missing, "substitute_verified": False}, "tool_calls": []}
        if missing:
            use_knn = self.feature_knowledge and self.adaptation_mode not in ("global", "median")
            action = "knn_imputation" if use_knn else "median_imputation"
            return {"action": action, "evidence": {"missing_fraction_by_feature": missing, "imputer_fit": "training_only", "feature_knowledge": self.feature_knowledge, "adaptation_mode": self.adaptation_mode or "risk_aware"}, "tool_calls": ["op.knn_imputation" if use_knn else "op.median_imputation"]}
        return {"action": "none", "evidence": {"missing_fraction_by_feature": {}}, "tool_calls": []}

    def _prepare(self, X):
        frame = X.reset_index(drop=True)
        if not frame.isna().to_numpy().any():
            return frame
        key = pd.util.hash_pandas_object(frame, index=False).values.tobytes()
        if key in self._prepared:
            return self._prepared[key]
        noncritical = [name for name in self.domain.feature_names if name not in self.domain.critical_features and frame[name].isna().any()]
        output = frame.copy()
        if noncritical and self.feature_knowledge and self.adaptation_mode not in ("global", "median"):
            if self._knn is None:
                self._knn = KNNImputer(n_neighbors=5, weights="distance").fit(self.data.train_X)
            filled = self._call("op.knn_imputation", lambda: self._knn.transform(frame))
            for name in noncritical:
                output.loc[output[name].isna(), name] = pd.Series(filled[:, self.domain.feature_names.index(name)])[output[name].isna()].to_numpy()
        elif noncritical:
            medians = self.data.train_X[noncritical].median()
            self._call("op.median_imputation", lambda: output.__setitem__(noncritical, output[noncritical].fillna(medians)))
        self._prepared[key] = output
        return output

    def fit_candidate(self):
        def run():
            if self.scenario.tool_failure == "fit_candidate":
                raise ToolFailure("injected_candidate_fit_failure")
            model = _model().fit(self.data.validation_X, self.data.validation_y)
            self.candidate = OffsetModel(model, self.scenario.candidate_bias, self.domain.physical_bounds)
            return self.candidate
        return self._call("op.parameter_residual_ridge", run)

    def shadow(self) -> dict[str, Any]:
        def run():
            rows = len(self.data.shadow_X)
            if self.candidate is None:
                raise ToolFailure("candidate_not_fitted")
            X = self._prepare(self.data.shadow_X)
            stable_pred = self.stable.predict(X)
            candidate_pred = self.candidate.predict(X)
            if self.data.shadow_y is None:
                return {"rows": rows, "labels_available": False, "current_rmse": None, "candidate_rmse": None, "current_unsafe_rate": None, "candidate_unsafe_rate": None, "candidate_interval_coverage": None, "candidate_predictions": candidate_pred, "input_missing_fraction": float(self.data.shadow_X.isna().mean().mean()), "input_physical_violations": 0}
            y = self.data.shadow_y
            stable_error = np.abs(y - stable_pred); candidate_error = np.abs(y - candidate_pred)
            return {"rows": rows, "labels_available": True, "current_rmse": float(np.sqrt(np.mean(stable_error ** 2))), "candidate_rmse": float(np.sqrt(np.mean(candidate_error ** 2))), "current_unsafe_rate": float((stable_error > self.policy["error_tolerance"]).mean()), "candidate_unsafe_rate": float((candidate_error > self.policy["error_tolerance"]).mean()), "candidate_interval_coverage": float((candidate_error <= self.interval_q).mean()), "candidate_predictions": candidate_pred, "input_missing_fraction": float(self.data.shadow_X.isna().mean().mean()), "input_physical_violations": 0}
        return self._call("op.shadow_evaluation", run)

    def gate(self, evidence: dict[str, Any]):
        cfg = {**self.policy, "physical_min": self.domain.physical_bounds[0], "physical_max": self.domain.physical_bounds[1]}
        def run():
            return AdmissionGate(cfg).decide(AdmissionEvidence(evidence["rows"], evidence["current_rmse"], evidence["candidate_rmse"], evidence["current_unsafe_rate"], evidence["candidate_unsafe_rate"], evidence["candidate_interval_coverage"], evidence["candidate_predictions"], evidence["input_missing_fraction"], evidence["input_physical_violations"]))
        return self._call("op.candidate_admission", run)

    def monitor(self) -> dict[str, Any]:
        def run():
            if self.candidate is None:
                raise ToolFailure("candidate_not_fitted")
            X = self._prepare(self.data.test_X)
            stable = self.stable.predict(X); candidate = self.candidate.predict(X)
            stable_rmse = float(np.sqrt(np.mean((self.data.test_y - stable) ** 2))); candidate_rmse = float(np.sqrt(np.mean((self.data.test_y - candidate) ** 2)))
            degraded = candidate_rmse > stable_rmse * (1 + float(self.policy["rollback_degradation"]))
            return {"rows": len(self.data.test_y), "stable_rmse": stable_rmse, "candidate_rmse": candidate_rmse, "degraded": degraded}
        return self._call("op.rollback_monitor", run)

    def predict(self, model, X: pd.DataFrame) -> np.ndarray:
        return self._call("op.output_validation", lambda: np.asarray(model.predict(self._prepare(X))))
