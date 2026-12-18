"""Optional external AutoML comparator for the 2.0 experiment matrix.

FLAML is a comparator, not the Agent. The search is time-bounded and uses only
an explicitly supplied chronological validation set; the nested holdout is never
passed to FLAML. Missing values are imputed using training data only.
"""

from __future__ import annotations

import importlib.util
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer

from ..evaluation.metrics import metrics


ESTIMATORS = ("lgbm", "rf", "extra_tree")


def available() -> bool:
    if importlib.util.find_spec("flaml") is None:
        return False
    try:
        from flaml import AutoML  # noqa: F401
        return True
    except ImportError:
        return False


def version() -> str | None:
    if not available():
        return None
    import flaml
    return getattr(flaml, "__version__", None)


class FLAMLComparator:
    def __init__(self, feature_names: list[str], seed: int, time_budget: float, estimators: tuple[str, ...] = ESTIMATORS):
        self.feature_names = list(feature_names)
        self.seed = int(seed)
        self.time_budget = float(time_budget)
        self.estimators = tuple(estimators)
        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True)
        self.automl = None
        self.search_seconds = 0.0
        self.trials = 0

    def fit(self, train: pd.DataFrame, validation: pd.DataFrame) -> "FLAMLComparator":
        if not available():
            raise RuntimeError("External AutoML baseline requires: pip install -e '.[automl]'")
        try:
            from flaml import AutoML
        except ImportError as exc:
            raise RuntimeError("FLAML AutoML extras are missing: pip install -e '.[automl]'") from exc
        x_train = self.imputer.fit_transform(train[self.feature_names])
        x_val = self.imputer.transform(validation[self.feature_names])
        self.automl = AutoML()
        start = time.perf_counter()
        self.automl.fit(
            X_train=x_train,
            y_train=train.target.to_numpy(dtype=float),
            X_val=x_val,
            y_val=validation.target.to_numpy(dtype=float),
            task="regression",
            metric="rmse",
            estimator_list=list(self.estimators),
            time_budget=self.time_budget,
            eval_method="holdout",
            seed=self.seed,
            n_jobs=1,
            verbose=0,
            ensemble=False,
            retrain_full=False,
        )
        self.search_seconds = time.perf_counter() - start
        self.trials = len(getattr(self.automl, "config_history", {}) or {})
        if self.automl.best_estimator is None:
            raise RuntimeError("FLAML did not produce a candidate within its time budget")
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        if self.automl is None:
            raise RuntimeError("FLAML comparator is not fitted")
        return np.asarray(self.automl.predict(self.imputer.transform(frame[self.feature_names])), dtype=float).reshape(-1)

    def metadata(self) -> dict[str, Any]:
        return {
            "library": "FLAML",
            "version": version(),
            "seed": self.seed,
            "time_budget_seconds": self.time_budget,
            "elapsed_seconds": self.search_seconds,
            "estimators": list(self.estimators),
            "best_estimator": self.automl.best_estimator if self.automl is not None else None,
            "best_config": self.automl.best_config if self.automl is not None else None,
            "best_validation_loss": self.automl.best_loss if self.automl is not None else None,
            "trials": self.trials,
            "selection_split": "chronological inner validation; no holdout labels",
            "retrain_full": False,
            "n_jobs": 1,
        }


def fit_automl(train: pd.DataFrame, validation: pd.DataFrame, feature_names: list[str], seed: int, time_budget: float) -> dict[str, Any]:
    model = FLAMLComparator(feature_names, seed, time_budget).fit(train, validation)
    pred = model.predict(validation)
    return {"model": model, "feature_names": list(feature_names), "seed": int(seed), "validation": metrics(validation.target.to_numpy(), pred), "validation_predictions": pred, "fit_seconds": model.search_seconds, "automl": model.metadata()}
