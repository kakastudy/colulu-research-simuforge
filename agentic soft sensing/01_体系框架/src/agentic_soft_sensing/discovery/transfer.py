"""Hierarchical capability transfer with strong direct-transfer fallback."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline

from ..evaluation.metrics import metrics
from .contracts import TRANSFER_ORDER, TransferContract
from .simulation import simulate_known_truth


def transfer_decision(required: list[str], required_units: dict[str, str | None], target: TransferContract, min_labels: int = 100) -> dict[str, Any]:
    if target.horizon_minutes != 60 or target.target_unit != "percent":
        return {"action": "reject_fallback", "reason": "target_unit_or_horizon_incompatible", "order": list(TRANSFER_ORDER)}
    if not target.same_process or (not target.same_asset and not target.cross_asset_authorized):
        return {"action": "reject_fallback", "reason": "process_or_cross_asset_authorization_missing", "order": list(TRANSFER_ORDER)}
    for name in required:
        expected = required_units.get(name)
        if name in target.available_features and expected is not None and target.feature_units.get(name) != expected:
            return {"action": "reject_fallback", "reason": f"unit_mismatch:{name}", "order": list(TRANSFER_ORDER)}
    missing = [name for name in required if name not in target.available_features]
    if not missing:
        return {"action": "direct_transfer", "reason": "schema_and_units_compatible", "order": list(TRANSFER_ORDER)}
    if set(missing).issubset(target.imputable_features):
        return {"action": "input_adaptation", "reason": "noncritical_missing_with_verified_imputation", "missing": missing, "order": list(TRANSFER_ORDER)}
    if set(missing).issubset(target.reconstructable_features):
        return {"action": "feature_reconstruction", "reason": "raw_dependencies_available", "missing": missing, "order": list(TRANSFER_ORDER)}
    if target.target_labels >= min_labels and len(missing) < len(required):
        return {"action": "model_adaptation", "reason": "target_labels_available_for_validation", "missing": missing, "order": list(TRANSFER_ORDER)}
    if target.target_labels >= 5 * min_labels:
        return {"action": "model_reconstruction", "reason": "sufficient_target_labels_but_schema_incompatible", "missing": missing, "order": list(TRANSFER_ORDER)}
    return {"action": "reject_fallback", "reason": "missing_critical_features_or_insufficient_labels", "missing": missing, "order": list(TRANSFER_ORDER)}


def run_transfer_simulation(seed: int = 42) -> dict[str, Any]:
    source = simulate_known_truth(n=1000, seed=seed, scenario="clean")
    frame = source["frame"].dropna().reset_index(drop=True)
    features = ["x_current", "x_lag3", "x_lag6"]
    train = frame.iloc[:600]; validation = frame.iloc[600:800]; test = frame.iloc[800:]
    source_model = Pipeline([("imputer", SimpleImputer(strategy="median")), ("model", Ridge(alpha=1.0))]).fit(train[features], train.target)
    direct = metrics(test.target.to_numpy(), source_model.predict(test[features]))
    missing = test[features].copy(); missing.loc[:, "x_lag6"] = np.nan
    imputed = metrics(test.target.to_numpy(), source_model.predict(missing))
    target_train = validation[features].copy(); target_y = validation.target.to_numpy() + .35
    target_test = test[features].copy(); target_truth = test.target.to_numpy() + .35
    offset = float(np.mean(target_y - source_model.predict(target_train)))
    adapted_metrics = metrics(target_truth, source_model.predict(target_test) + offset)
    direct_shift = metrics(target_truth, source_model.predict(target_test))
    scratch = Pipeline([("imputer", SimpleImputer(strategy="median")), ("model", Ridge(alpha=1.0))]).fit(target_train, target_y)
    scratch_metrics = metrics(target_truth, scratch.predict(target_test))
    base = {"asset_id": "synthetic_A", "process": "synthetic_process", "target_unit": "percent", "horizon_minutes": 60, "available_features": tuple(features), "feature_units": {f: "synthetic" for f in features}, "same_asset": True, "same_process": True}
    decisions = []
    for name, overrides in (("identical", {}), ("imputable", {"available_features": ("x_current", "x_lag3"), "imputable_features": ("x_lag6",)}), ("reconstructable", {"available_features": ("x_current", "x_lag3"), "reconstructable_features": ("x_lag6",)}), ("target_labels", {"available_features": ("x_current", "x_lag3"), "target_labels": 200}), ("rebuild", {"available_features": (), "target_labels": 500}), ("cross_asset_blocked", {"same_asset": False, "cross_asset_authorized": False})):
        decisions.append({"scenario": name, **transfer_decision(features, {f: "synthetic" for f in features}, TransferContract(**{**base, **overrides}))})
    return {"seed": seed, "scope": "synthetic_contract_and_controlled_transfer; not cross-device evidence", "decisions": decisions, "metrics": {"direct": direct, "input_imputation": imputed, "shift_direct": direct_shift, "shift_adapted": adapted_metrics, "shift_scratch": scratch_metrics}, "negative_transfer": bool(adapted_metrics["rmse"] > direct_shift["rmse"])}
