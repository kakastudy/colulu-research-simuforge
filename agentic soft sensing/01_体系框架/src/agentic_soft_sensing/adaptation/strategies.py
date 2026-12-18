from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer, KNNImputer, SimpleImputer
from sklearn.linear_model import BayesianRidge, Ridge
from sklearn.metrics import mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .missingness import apply_mask, process_groups


LABEL_HISTORY = ["last_si", "si_mean_3", "si_age_minutes", "released_label_count_24h"]
PROTECTED = LABEL_HISTORY + ["sensor_age_minutes"]


def fit_ridge(X: pd.DataFrame, y: np.ndarray, alpha: float = 1.0) -> Pipeline:
    model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("ridge", Ridge(alpha=alpha))])
    model.fit(X, y)
    return model


def predict(model: Pipeline, X: pd.DataFrame) -> np.ndarray:
    return np.asarray(model.predict(X), dtype=float).reshape(-1)


def _rmse(y: np.ndarray, pred: np.ndarray) -> float:
    return float(np.sqrt(mean_squared_error(y, pred)))


def training_importance(train: pd.DataFrame, feature_names: list[str], groups: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    split = int(len(train) * (1 - cfg["importance_holdout_fraction"]))
    if split < 20 or len(train) - split < 20:
        raise ValueError("Not enough training rows for importance holdout")
    fit = train.iloc[:split]
    hold = train.iloc[split:]
    model = fit_ridge(fit[feature_names], fit.target.to_numpy(), cfg["ridge_alpha"])
    base = _rmse(hold.target.to_numpy(), predict(model, hold[feature_names]))
    values = {}
    for gi, group in enumerate(groups):
        deltas = []
        columns = [name for name in (f"latest__{group}", f"mean6h__{group}") if name in feature_names]
        for repeat in range(cfg["importance_permutations"]):
            rng = np.random.default_rng(np.random.SeedSequence([cfg["importance_seed"], gi, repeat]))
            perm = rng.permutation(len(hold))
            X = hold[feature_names].copy().reset_index(drop=True)
            for column in columns:
                X[column] = X[column].to_numpy()[perm]
            deltas.append(_rmse(hold.target.to_numpy(), predict(model, X)) - base)
        values[group] = {"mean_rmse_increase": float(np.mean(deltas)), "std_rmse_increase": float(np.std(deltas)), "repeats": cfg["importance_permutations"]}
    order = sorted(groups, key=lambda group: (-values[group]["mean_rmse_increase"], group))
    corr = train[[f"latest__{group}" for group in groups]].corr().to_numpy()
    redundancy = {}
    for gi, group in enumerate(groups):
        candidates = [(groups[j], float(corr[gi, j])) for j in range(len(groups)) if j != gi and np.isfinite(corr[gi, j])]
        candidates.sort(key=lambda item: (-abs(item[1]), item[0]))
        redundancy[group] = candidates[:3]
    return {"method": "grouped_permutation_on_chronological_training_holdout", "base_holdout_rmse": base, "order": order, "values": values, "redundancy_top3": redundancy, "training_rows": len(train), "fit_rows": split, "holdout_rows": len(train) - split}


class GroupImputers:
    def __init__(self, train: pd.DataFrame, feature_names: list[str], groups: list[str], cfg: dict[str, Any]):
        self.feature_names = feature_names
        self.groups = groups
        self.cfg = cfg
        self.scaler = StandardScaler().fit(train[feature_names])
        scaled = self.scaler.transform(train[feature_names])
        reference_n = min(cfg["knn_reference_rows"], len(train))
        indices = np.linspace(0, len(train) - 1, reference_n, dtype=int)
        self.knn = KNNImputer(n_neighbors=cfg["knn_neighbors"], weights=cfg["knn_weights"]).fit(scaled[indices])
        rng = np.random.default_rng(cfg["mice_training_seed"])
        training_mask = rng.random((len(train), len(groups))) < cfg["mice_training_mask_fraction"]
        for gi in range(len(groups)):
            if not training_mask[:, gi].any():
                training_mask[gi % len(train), gi] = True
        masked = apply_mask(train, feature_names, groups, training_mask)
        scaled_masked = self.scaler.transform(masked[feature_names])
        self.mice = IterativeImputer(estimator=BayesianRidge(), sample_posterior=cfg["mice_sample_posterior"], max_iter=cfg["mice_max_iter"], n_nearest_features=cfg["mice_n_nearest_features"], initial_strategy="median", random_state=cfg["mice_training_seed"], skip_complete=True, keep_empty_features=True)
        self.mice.fit(scaled_masked)
        self.training_mask_fraction = float(training_mask.mean())
        self.knn_reference_rows = reference_n

    def transform(self, method: str, X: pd.DataFrame, seed: int) -> pd.DataFrame:
        if not np.isnan(X.to_numpy(dtype=float)).any():
            return X.copy()
        scaled = self.scaler.transform(X[self.feature_names])
        if method == "knn":
            filled = self.knn.transform(scaled)
        elif method == "mice":
            self.mice.random_state_ = np.random.RandomState(seed)
            filled = self.mice.transform(scaled)
        else:
            raise ValueError(f"Unknown imputer: {method}")
        raw = self.scaler.inverse_transform(filled)
        result = pd.DataFrame(raw, columns=self.feature_names, index=X.index)
        observed = X.notna().to_numpy()
        result = result.where(~observed, X.to_numpy())
        return result


@dataclass
class SubsetModel:
    model_id: str
    groups: tuple[str, ...]
    features: list[str]
    model: Pipeline
    validation_rmse: float | None = None


class SubsetBank:
    def __init__(self, train: pd.DataFrame, validation: pd.DataFrame, feature_names: list[str], groups: list[str], importance: dict[str, Any], cfg: dict[str, Any]):
        self.groups = groups
        self.group_index = {group: index for index, group in enumerate(groups)}
        self.feature_names = feature_names
        self.models: dict[str, SubsetModel] = {}
        order = importance["order"]
        definitions = {"all": tuple(groups), "label_history": (), **{f"top{size}": tuple(order[:size]) for size in cfg["subset_sizes"]}}
        top = order[:cfg["fixed_subset_size"]]
        for primary in top:
            candidates = importance["redundancy_top3"][primary]
            replacement = next((name for name, corr in candidates if name not in top and abs(corr) >= cfg["redundancy_correlation_threshold"]), None)
            if replacement:
                definitions[f"replace_{primary}_with_{replacement}"] = tuple([group for group in top if group != primary] + [replacement])
            else:
                definitions[f"drop_{primary}"] = tuple(group for group in top if group != primary)
        for model_id, selected in definitions.items():
            features = [name for name in feature_names if name in PROTECTED or (name.startswith(("latest__", "mean6h__")) and name.split("__", 1)[1] in selected)]
            if model_id == "label_history":
                features = LABEL_HISTORY.copy()
            model = fit_ridge(train[features], train.target.to_numpy(), cfg["ridge_alpha"])
            val_rmse = _rmse(validation.target.to_numpy(), predict(model, validation[features]))
            self.models[model_id] = SubsetModel(model_id, tuple(selected), features, model, val_rmse)
        self.ranking = sorted(self.models, key=lambda key: (self.models[key].validation_rmse, key != "all", key))
        self.fixed = self.models[f"top{cfg['fixed_subset_size']}"]

    def predict(self, X: pd.DataFrame, mask: np.ndarray) -> tuple[np.ndarray, list[str]]:
        output = np.full(len(X), np.nan)
        chosen = [""] * len(X)
        for model_id in self.ranking:
            item = self.models[model_id]
            indices = [self.group_index[group] for group in item.groups]
            available = ~mask[:, indices].any(axis=1) if indices else np.ones(len(X), dtype=bool)
            take = available & ~np.isfinite(output)
            if not take.any():
                continue
            output[take] = predict(item.model, X.loc[take, item.features])
            for row in np.flatnonzero(take):
                chosen[row] = model_id
        if not np.isfinite(output).all():
            raise RuntimeError("Subset bank could not produce finite predictions")
        return output, chosen

    def fixed_predict(self, X: pd.DataFrame) -> np.ndarray:
        return predict(self.fixed.model, X[self.fixed.features])

    def label_predict(self, X: pd.DataFrame) -> np.ndarray:
        return predict(self.models["label_history"].model, X[self.models["label_history"].features])

    def summary(self) -> dict[str, Any]:
        return {"ranking": self.ranking, "models": {key: {"groups": list(item.groups), "features": item.features, "validation_rmse": item.validation_rmse} for key, item in self.models.items()}}
