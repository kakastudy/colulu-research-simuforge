"""Bounded model discovery with fixed baselines and validation-only selection."""

import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cross_decomposition import PLSRegression
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..evaluation.metrics import metrics
from ..models.baselines import PersistenceModel, predict_flat
from .contracts import CandidateSpec


MODEL_PARAMS = {
    "ridge1": {"alpha": 1.0},
    "ridge10": {"alpha": 10.0},
    "pls8": {"n_components": 8, "scale": False},
    "extra_trees": {"n_estimators": 100, "min_samples_leaf": 8, "max_features": .8, "n_jobs": 2},
    "hist_gradient": {"max_iter": 120, "max_leaf_nodes": 15, "learning_rate": .08, "l2_regularization": 1.0, "early_stopping": False},
    "random_forest": {"n_estimators": 100, "max_depth": 12, "min_samples_leaf": 5, "max_features": .8, "n_jobs": 2},
}


def build_estimator(model: str, params: dict[str, Any] | None = None, seed: int = 42):
    params = {**MODEL_PARAMS.get(model, {}), **(params or {})}
    if model == "persistence":
        return PersistenceModel()
    if model.startswith("ridge"):
        return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("model", Ridge(**params))])
    if model.startswith("pls"):
        return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("model", PLSRegression(**params))])
    if model == "extra_trees":
        return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", ExtraTreesRegressor(random_state=seed, **params))])
    if model == "hist_gradient":
        return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", HistGradientBoostingRegressor(random_state=seed, **params))])
    if model == "random_forest":
        return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", RandomForestRegressor(random_state=seed, **params))])
    raise ValueError(f"Unsupported 2.0 model: {model}")


def fit_candidate(spec: CandidateSpec, frame: pd.DataFrame, validation: pd.DataFrame, feature_names: list[str], seed: int = 42) -> dict[str, Any]:
    if not feature_names or len(feature_names) != len(set(feature_names)):
        raise ValueError("Candidate feature names must be nonempty and unique")
    if not set(feature_names).issubset(frame.columns) or not set(feature_names).issubset(validation.columns):
        raise ValueError("Candidate feature contract mismatch")
    params = dict(spec.params)
    if spec.model.startswith("pls"):
        params["n_components"] = min(int(params.get("n_components", 8)), len(feature_names), len(frame) - 1)
    model = build_estimator(spec.model, params, seed)
    start = time.perf_counter()
    model.fit(frame[feature_names], frame["target"].to_numpy(dtype=float))
    fit_seconds = time.perf_counter() - start
    val_pred = predict_flat(model, validation[feature_names])
    return {"spec": spec.to_dict(), "seed": seed, "feature_names": feature_names, "feature_count": len(feature_names), "fit_seconds": fit_seconds, "validation": metrics(validation["target"].to_numpy(dtype=float), val_pred), "validation_predictions": val_pred, "model": model}


def select_candidate(results: list[dict[str, Any]], baseline_rmse: float, min_improvement: float = .005, fallback_id: str = "fixed_pls") -> dict[str, Any]:
    if not results:
        raise ValueError("No candidate results")
    ordered = sorted(results, key=lambda r: (r["validation"]["rmse"], r["feature_count"], r["spec"]["id"], r["seed"]))
    best = ordered[0]
    if best["spec"]["id"] == fallback_id or best["validation"]["rmse"] > baseline_rmse * (1 - min_improvement):
        fallback = next((r for r in results if r["spec"]["id"] == fallback_id), None)
        if fallback is not None:
            return {"selected": fallback, "reason": "keep_baseline_validation_margin_not_met", "best_candidate": best}
    return {"selected": best, "reason": "validation_winner", "best_candidate": best}


def fixed_specs() -> list[CandidateSpec]:
    return [CandidateSpec("fixed_persistence", "base", "persistence", {}, "fixed"), CandidateSpec("fixed_ridge", "base", "ridge1", {}, "fixed"), CandidateSpec("fixed_pls", "base", "pls8", {}, "fixed"), CandidateSpec("fixed_rf", "base", "random_forest", {}, "fixed")]


def feature_trial_specs(feature_sets: dict[str, list[str]]) -> list[CandidateSpec]:
    return [CandidateSpec(f"feature_{name}_ridge10", name, "ridge10", {}, "feature_discovery") for name in feature_sets if name != "base"] + [CandidateSpec("feature_base_ridge10", "base", "ridge10", {}, "feature_discovery")]


def model_trial_specs(feature_sets: dict[str, list[str]]) -> list[CandidateSpec]:
    specs = []
    for name in ("manual", "agent_union"):
        if name not in feature_sets:
            continue
        for model in (("extra_trees", "hist_gradient") if name == "manual" else ("pls8", "extra_trees", "hist_gradient")):
            specs.append(CandidateSpec(f"model_{name}_{model}", name, model, {}, "model_discovery"))
    for name in ("label_history", "sensor_lag"):
        if name in feature_sets:
            specs.append(CandidateSpec(f"model_{name}_extra_trees", name, "extra_trees", {}, "model_discovery"))
    return specs


def strategy_candidates(feature_sets: dict[str, list[str]]) -> dict[str, list[str]]:
    auto = ["feature_manual_ridge10", "feature_label_history_ridge10", "feature_sensor_lag_ridge10", "feature_sensor_rolling_ridge10", "feature_process_ridge10", "model_manual_extra_trees", "model_manual_hist_gradient", "model_label_history_extra_trees", "model_sensor_lag_extra_trees"]
    agent = ["feature_agent_union_ridge10", "model_agent_union_pls8", "model_agent_union_extra_trees", "model_agent_union_hist_gradient", "model_label_history_extra_trees", "model_sensor_lag_extra_trees"]
    manual = ["feature_manual_ridge10", "model_manual_extra_trees", "model_manual_hist_gradient"]
    return {"auto": [x for x in auto if x in {s.id for s in feature_trial_specs(feature_sets) + model_trial_specs(feature_sets)}], "agent": [x for x in agent if x in {s.id for s in feature_trial_specs(feature_sets) + model_trial_specs(feature_sets)}], "manual": [x for x in manual if x in {s.id for s in feature_trial_specs(feature_sets) + model_trial_specs(feature_sets)}]}


def aggregate_seed_results(rows: list[dict[str, Any]], metric: str = "rmse") -> dict[str, Any]:
    values = [r["validation"][metric] for r in rows if r["validation"].get(metric) is not None]
    return {"mean": float(np.mean(values)) if values else None, "std": float(np.std(values)) if values else None, "seeds": [r["seed"] for r in rows], "n": len(values)}
