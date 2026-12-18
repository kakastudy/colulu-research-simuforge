from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.cross_decomposition import PLSRegression
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR


class PersistenceModel(RegressorMixin, BaseEstimator):
    def __init__(self, feature: str = "last_si"):
        self.feature = feature

    def fit(self, X, y):
        if self.feature not in X.columns:
            raise ValueError(f"Persistence model requires {self.feature}")
        self.n_features_in_ = X.shape[1]
        return self

    def predict(self, X):
        if self.feature not in X.columns:
            raise ValueError(f"Persistence model requires {self.feature}")
        return np.asarray(X[self.feature], dtype=float)


def build_model(model_id: str, manifest: dict[str, Any], seed: int = 42):
    params = dict(manifest.get("parameters", {}))
    if model_id == "persistence":
        return PersistenceModel()
    if model_id == "ridge":
        estimator = Ridge(**params)
        return Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler()), ("model", estimator)])
    if model_id == "pls":
        estimator = PLSRegression(**params)
        return Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler()), ("model", estimator)])
    if model_id == "svr":
        estimator = SVR(**params)
        return Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler()), ("model", estimator)])
    if model_id == "random_forest":
        params.setdefault("random_state", seed)
        estimator = RandomForestRegressor(**params)
        return Pipeline([("imputer", SimpleImputer(strategy="median")), ("model", estimator)])
    raise ValueError(f"Unsupported baseline model: {model_id}")


def predict_flat(model, X: pd.DataFrame) -> np.ndarray:
    prediction = np.asarray(model.predict(X))
    return prediction.reshape(-1)
