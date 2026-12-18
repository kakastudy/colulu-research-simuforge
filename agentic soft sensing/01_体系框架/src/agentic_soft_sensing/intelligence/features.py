from typing import Any

import numpy as np
import pandas as pd

from ..adaptation.strategies import LABEL_HISTORY, PROTECTED, fit_ridge, predict, training_importance
from ..evaluation.metrics import metrics


def _rank(order: list[str]) -> dict[str, int]:
    return {group: index + 1 for index, group in enumerate(order)}


def _spearman(a: list[str], b: list[str]) -> float:
    ra, rb = _rank(a), _rank(b)
    x = np.array([ra[group] for group in a], dtype=float)
    y = np.array([rb[group] for group in a], dtype=float)
    return float(np.corrcoef(x, y)[0, 1]) if np.std(x) and np.std(y) else 0.0


def feature_intelligence(train: pd.DataFrame, validation: pd.DataFrame, test: pd.DataFrame, feature_names: list[str], groups: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    folds = np.array_split(np.arange(len(train)), cfg["feature_blocks"])
    fold_results = []
    for fold_index, indices in enumerate(folds):
        block = train.iloc[indices].reset_index(drop=True)
        local_cfg = {"importance_holdout_fraction": 0.30, "importance_permutations": cfg["feature_permutations"], "importance_seed": cfg["feature_importance_seed"] + fold_index, "ridge_alpha": cfg["ridge_alpha"]}
        item = training_importance(block, feature_names, groups, local_cfg)
        fold_results.append({"fold": fold_index, "rows": len(block), "start": str(block.target_time.min()), "end": str(block.target_time.max()), **item})
    ranks = {group: [fold["order"].index(group) + 1 for fold in fold_results] for group in groups}
    stability = {group: {"mean_rank": float(np.mean(ranks[group])), "rank_std": float(np.std(ranks[group])), "ranks": ranks[group]} for group in groups}
    stable_order = sorted(groups, key=lambda group: (stability[group]["mean_rank"], stability[group]["rank_std"], group))
    full_cfg = {"importance_holdout_fraction": 0.20, "importance_permutations": cfg["feature_permutations"], "importance_seed": cfg["feature_importance_seed"], "ridge_alpha": cfg["ridge_alpha"]}
    full = training_importance(train, feature_names, groups, full_cfg)
    pairwise = []
    for i in range(len(fold_results)):
        for j in range(i + 1, len(fold_results)):
            a, b = fold_results[i]["order"], fold_results[j]["order"]
            top = cfg["feature_top_k"]
            pairwise.append({"fold_a": i, "fold_b": j, "spearman": _spearman(a, b), "topk_jaccard": len(set(a[:top]) & set(b[:top])) / len(set(a[:top]) | set(b[:top]))})
    rng = np.random.default_rng(cfg["feature_random_seed"])
    random_groups = list(rng.choice(groups, size=cfg["feature_top_k"], replace=False))
    selections = {"all": groups, "stable_topk": stable_order[:cfg["feature_top_k"]], "full_topk": full["order"][:cfg["feature_top_k"]], "random_topk": random_groups, "label_history": []}
    downstream = []
    for name, selected in selections.items():
        cols = [feature for feature in feature_names if feature in PROTECTED or (feature.startswith(("latest__", "mean6h__")) and feature.split("__", 1)[1] in selected)]
        if name == "label_history":
            cols = LABEL_HISTORY.copy()
        model = fit_ridge(train[cols], train.target.to_numpy(), cfg["ridge_alpha"])
        row = {"selection": name, "groups": selected, "feature_count": len(cols)}
        for split_name, frame in (("validation", validation), ("test", test)):
            row[split_name] = metrics(frame.target.to_numpy(), predict(model, frame[cols]))
        downstream.append(row)
    return {"method": "chronological_block_grouped_permutation_importance", "folds": fold_results, "stability": stability, "stable_order": stable_order, "full_order": full["order"], "pairwise": pairwise, "mean_spearman": float(np.mean([row["spearman"] for row in pairwise])), "mean_topk_jaccard": float(np.mean([row["topk_jaccard"] for row in pairwise])), "redundancy": full["redundancy_top3"], "downstream": downstream}
