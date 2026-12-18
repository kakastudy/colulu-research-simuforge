from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler


@dataclass
class Preprocessor:
    imputer: SimpleImputer
    scaler: StandardScaler

    def transform(self, X):
        return self.scaler.transform(self.imputer.transform(X))


@dataclass
class SourceModel:
    preprocessor: Preprocessor
    model: Ridge

    def predict(self, X):
        return self.model.predict(self.preprocessor.transform(X))


@dataclass
class TransferContext:
    source_X: pd.DataFrame
    source_y: np.ndarray
    target_unlabeled_X: pd.DataFrame
    source_model: SourceModel
    target_preprocessor: Preprocessor
    coral_matrix: np.ndarray
    shift: dict[str, float]


def fit_preprocessor(X: pd.DataFrame) -> Preprocessor:
    imputer = SimpleImputer(strategy="median")
    scaler = StandardScaler()
    scaler.fit(imputer.fit_transform(X))
    return Preprocessor(imputer=imputer, scaler=scaler)


def fit_source(X: pd.DataFrame, y: np.ndarray, alpha: float = 1.0) -> SourceModel:
    preprocessor = fit_preprocessor(X)
    model = Ridge(alpha=alpha)
    model.fit(preprocessor.transform(X), y)
    return SourceModel(preprocessor=preprocessor, model=model)


def _matrix_power(matrix: np.ndarray, power: float) -> np.ndarray:
    values, vectors = np.linalg.eigh((matrix + matrix.T) / 2)
    values = np.maximum(values, 1e-12)
    return (vectors * (values ** power)) @ vectors.T


def make_context(source_X: pd.DataFrame, source_y: np.ndarray, target_unlabeled_X: pd.DataFrame, source_alpha: float = 1.0, coral_regularization: float = 0.001) -> TransferContext:
    source_model = fit_source(source_X, source_y, alpha=source_alpha)
    target_preprocessor = fit_preprocessor(target_unlabeled_X)
    source_z = source_model.preprocessor.transform(source_X)
    target_z = target_preprocessor.transform(target_unlabeled_X)
    target_in_source_space = source_model.preprocessor.transform(target_unlabeled_X)
    source_cov = np.cov(source_z, rowvar=False) + coral_regularization * np.eye(source_z.shape[1])
    target_cov = np.cov(target_z, rowvar=False) + coral_regularization * np.eye(target_z.shape[1])
    coral = _matrix_power(target_cov, -0.5) @ _matrix_power(source_cov, 0.5)
    mean_shift = float(np.mean(np.abs(np.mean(target_in_source_space, axis=0) - np.mean(source_z, axis=0))))
    target_cov_source_space = np.cov(target_in_source_space, rowvar=False) + coral_regularization * np.eye(source_z.shape[1])
    cov_shift = float(np.linalg.norm(target_cov_source_space - source_cov, ord="fro") / max(np.linalg.norm(source_cov, ord="fro"), 1e-12))
    return TransferContext(source_X, source_y, target_unlabeled_X, source_model, target_preprocessor, coral, {"mean_shift": mean_shift, "covariance_shift": cov_shift})


def fit_scratch(context: TransferContext, X: pd.DataFrame, y: np.ndarray, alpha: float = 1.0):
    if len(y) == 0:
        return None
    model = Ridge(alpha=alpha)
    model.fit(context.target_preprocessor.transform(X), y)
    return ("scratch", model)


def fit_fine_tune(context: TransferContext, X: pd.DataFrame, y: np.ndarray, alpha: float = 10.0):
    if len(y) == 0:
        return None
    source_z = context.source_model.preprocessor.transform(X)
    residual = y - context.source_model.model.predict(source_z)
    model = Ridge(alpha=alpha)
    model.fit(source_z, residual)
    return ("fine_tune", model)


def predict_strategy(strategy: str, context: TransferContext, X: pd.DataFrame, fitted: dict[str, Any]) -> np.ndarray:
    if strategy == "T1_direct":
        return context.source_model.predict(X)
    if strategy == "T3_feature_alignment":
        return context.source_model.model.predict(context.target_preprocessor.transform(X))
    if strategy == "T4_coral":
        return context.source_model.model.predict(context.target_preprocessor.transform(X) @ context.coral_matrix)
    if strategy == "T0_from_scratch":
        if fitted.get("T0_from_scratch") is None:
            raise ValueError("T0 unavailable without target labels")
        return fitted["T0_from_scratch"][1].predict(context.target_preprocessor.transform(X))
    if strategy == "T2_fine_tune":
        if fitted.get("T2_fine_tune") is None:
            raise ValueError("T2 unavailable without target labels")
        source_z = context.source_model.preprocessor.transform(X)
        return context.source_model.model.predict(source_z) + fitted["T2_fine_tune"][1].predict(source_z)
    raise ValueError(strategy)


def rule_selection(budget_n: int, shift: dict[str, float], threshold: float = 0.10) -> str:
    if budget_n == 0:
        return "T4_coral" if shift["mean_shift"] > threshold else "T1_direct"
    if budget_n < 50:
        return "T3_feature_alignment" if shift["mean_shift"] > threshold else "T1_direct"
    if budget_n < 500:
        return "T2_fine_tune"
    return "T0_from_scratch" if shift["mean_shift"] > threshold * 2 else "T2_fine_tune"


def agent_selection(context: TransferContext, X: pd.DataFrame, y: np.ndarray, budget_n: int, shift_threshold: float, min_internal: int, internal_train_fraction: float, scratch_alpha: float, residual_alpha: float, model_manifest: dict[str, Any], transfer_tools: list[str]) -> tuple[str, list[str]]:
    plan = ["parse_capability_profile", "check_transfer_tools", "estimate_domain_shift", "check_label_budget", f"model_type={model_manifest['model_type']}", f"transfer_capability={model_manifest['transfer_capability']}"]
    parameter_tool_supported = model_manifest["model_type"] == "linear_regression" and "op.parameter_residual_ridge" in transfer_tools
    if budget_n < min_internal:
        plan.append("fallback_rule_due_to_insufficient_internal_evidence")
        return rule_selection(budget_n, context.shift, shift_threshold), plan
    split = int(len(y) * internal_train_fraction)
    if split < 3 or len(y) - split < 2:
        plan.append("fallback_rule_due_to_small_internal_holdout")
        return rule_selection(budget_n, context.shift, shift_threshold), plan
    train_X, val_X = X.iloc[:split], X.iloc[split:]
    train_y, val_y = y[:split], y[split:]
    fitted = {"T0_from_scratch": fit_scratch(context, train_X, train_y, scratch_alpha)}
    if parameter_tool_supported:
        fitted["T2_fine_tune"] = fit_fine_tune(context, train_X, train_y, residual_alpha)
    scores = {}
    candidates = ["T1_direct", "T3_feature_alignment", "T4_coral", "T0_from_scratch"]
    if parameter_tool_supported:
        candidates.append("T2_fine_tune")
    for strategy in candidates:
        prediction = predict_strategy(strategy, context, val_X, fitted)
        scores[strategy] = float(np.sqrt(np.mean((val_y - prediction) ** 2)))
    plan.append("chronological_internal_holdout")
    order = ["T1_direct", "T3_feature_alignment", "T4_coral", "T2_fine_tune", "T0_from_scratch"]
    selected = min([strategy for strategy in order if strategy in scores], key=lambda strategy: scores[strategy])
    plan.append(f"selected={selected}")
    return selected, plan
