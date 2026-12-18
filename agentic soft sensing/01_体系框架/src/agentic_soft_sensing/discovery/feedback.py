"""Evidence-driven feedback for 2.0 discovery; no holdout feedback is allowed."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from ..evaluation.metrics import metrics
from ..models.baselines import predict_flat
from .features import rank_features
from .models import build_estimator


@dataclass(frozen=True)
class FeedbackPolicy:
    max_rounds: int = 3
    min_improvement: float = .005
    min_block_wins: int = 3
    block_count: int = 4
    feature_top_k: int = 12
    feature_expand_k: int = 24
    oof_splits: int = 3
    hybrid_weights: tuple[float, ...] = (.25, .5, .75, 1.0)
    max_feature_count: int = 96

    def __post_init__(self):
        if self.max_rounds < 1 or self.block_count < 1 or not 0 <= self.min_block_wins <= self.block_count:
            raise ValueError("Invalid feedback rounds or block gate")
        if not 0 <= self.min_improvement < 1 or self.oof_splits < 2 or self.feature_top_k < 1:
            raise ValueError("Invalid feedback policy")


class FeedbackLedger:
    def __init__(self):
        self.events: list[dict[str, Any]] = []

    def record(self, event: str, **payload) -> dict[str, Any]:
        previous = self.events[-1]["sha256"] if self.events else None
        row = {"sequence": len(self.events) + 1, "event": event, "previous_sha256": previous, **payload}
        row["sha256"] = hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()
        self.events.append(row)
        return row

    def to_dict(self) -> dict[str, Any]:
        return {"events": self.events, "event_count": len(self.events), "head_sha256": self.events[-1]["sha256"] if self.events else None, "holdout_used": False}


class ResidualHybrid:
    """Frozen base model plus a training-only OOF residual correction."""

    def __init__(self, base, base_features: list[str], residual, residual_features: list[str], weight: float):
        self.base = base; self.base_features = list(base_features); self.residual = residual
        self.residual_features = list(residual_features); self.weight = float(weight)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        base = predict_flat(self.base, frame[self.base_features])
        residual = np.asarray(self.residual.predict(frame[self.residual_features]), dtype=float).reshape(-1)
        return base + self.weight * residual


def _estimator(model: str, features: list[str], rows: int):
    params = {"n_components": min(8, len(features), rows - 1)} if model.startswith("pls") else {}
    return build_estimator(model, params)


def oof_predictions(train: pd.DataFrame, feature_names: list[str], model: str = "pls8", splits: int = 3) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Chronological OOF predictions on training rows only; initial warm-up remains NaN."""
    if len(train) < max(100, splits * 20):
        raise ValueError("Insufficient training rows for chronological OOF feedback")
    out = np.full(len(train), np.nan); folds = []
    for k, (tr, te) in enumerate(TimeSeriesSplit(n_splits=splits).split(train)):
        estimator = _estimator(model, feature_names, len(tr))
        estimator.fit(train.iloc[tr][feature_names], train.iloc[tr].target.to_numpy())
        pred = predict_flat(estimator, train.iloc[te][feature_names])
        out[te] = pred
        folds.append({"fold": k, "train_rows": len(tr), "validation_rows": len(te), "rmse": float(np.sqrt(np.mean((train.iloc[te].target.to_numpy() - pred) ** 2)))})
    return out, folds


def residual_ranking(train: pd.DataFrame, dynamic_names: list[str], oof: np.ndarray, top_k: int, min_nonmissing: float = .8) -> list[dict[str, Any]]:
    finite = np.isfinite(oof) & np.isfinite(train.target.to_numpy())
    if finite.sum() < 50:
        return []
    frame = train.loc[finite].copy(); frame["target"] = train.target.to_numpy()[finite] - oof[finite]
    return rank_features(frame, dynamic_names, min_nonmissing=min_nonmissing)[:top_k]


def _safe_metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, Any]:
    if np.isfinite(pred).all() and np.isfinite(y).all():
        return metrics(y, pred)
    return {"n": int(len(y)), "rmse": None, "mae": None, "r2": None, "bias": None, "finite": False}


def block_wins(y: np.ndarray, candidate: np.ndarray, baseline: np.ndarray, blocks: int = 4) -> dict[str, Any]:
    y = np.asarray(y, float); candidate = np.asarray(candidate, float); baseline = np.asarray(baseline, float)
    rows = []
    for i, idx in enumerate(np.array_split(np.arange(len(y)), blocks)):
        if not len(idx): continue
        c = float(np.sqrt(np.mean((y[idx] - candidate[idx]) ** 2))); b = float(np.sqrt(np.mean((y[idx] - baseline[idx]) ** 2)))
        rows.append({"block": i, "rows": len(idx), "candidate_rmse": c, "baseline_rmse": b, "win": c < b})
    return {"wins": sum(r["win"] for r in rows), "blocks": len(rows), "details": rows}


def gate_candidate(y: np.ndarray, candidate: np.ndarray, baseline: np.ndarray, policy: FeedbackPolicy) -> dict[str, Any]:
    finite = bool(np.isfinite(candidate).all() and np.isfinite(y).all() and np.isfinite(baseline).all())
    c = float(np.sqrt(np.mean((y - candidate) ** 2))) if finite else None; b = float(np.sqrt(np.mean((y - baseline) ** 2))) if np.isfinite(y).all() and np.isfinite(baseline).all() else None
    blocks = block_wins(y, candidate, baseline, policy.block_count) if finite else {"wins": 0, "blocks": 0, "details": []}
    margin = bool(c is not None and b is not None and c <= b * (1 - policy.min_improvement))
    stable = blocks["wins"] >= policy.min_block_wins
    accept = finite and margin and stable
    reasons = []
    if not finite: reasons.append("nonfinite_candidate")
    if not margin: reasons.append("validation_margin_not_met")
    if not stable: reasons.append("chronological_block_wins_not_met")
    if accept: reasons.append("margin_and_block_wins_met")
    return {"decision": "shadow_only" if accept else "keep_baseline", "accepted": accept, "deployment_allowed": False, "candidate_rmse": c, "baseline_rmse": b, "relative_improvement": (b - c) / max(b, 1e-12) if c is not None and b is not None else None, "block_wins": blocks["wins"], "blocks": blocks["blocks"], "reasons": reasons, "block_details": blocks["details"]}


def select_stable_fallback(fixed: dict[str, dict[str, Any]], val: pd.DataFrame, min_improvement: float = .005, min_block_wins: int = 4) -> dict[str, Any]:
    """Choose a fixed fallback only if it beats historical PLS in every required inner block."""
    baseline = fixed["fixed_pls"]; policy = FeedbackPolicy(min_improvement=min_improvement, min_block_wins=min_block_wins, block_count=4)
    eligible = []
    for cid, row in fixed.items():
        if cid == "fixed_pls": continue
        gate = gate_candidate(val.target.to_numpy(), row["validation_predictions"], baseline["validation_predictions"], policy)
        if gate["accepted"]: eligible.append((row["validation"]["rmse"], cid, row))
    return min(eligible, key=lambda x: (x[0], x[1]))[2] if eligible else baseline


def _fit_linear(train: pd.DataFrame, val: pd.DataFrame, features: list[str], model: str, candidate_id: str) -> dict[str, Any]:
    estimator = _estimator(model, features, len(train))
    estimator.fit(train[features], train.target.to_numpy())
    pred = predict_flat(estimator, val[features])
    return {"id": candidate_id, "model": estimator, "features": list(features), "validation_predictions": pred, "validation": _safe_metrics(val.target.to_numpy(), pred)}


def run_feedback_discovery(train: pd.DataFrame, val: pd.DataFrame, base_names: list[str], dynamic_names: list[str], baseline: dict[str, Any], policy: FeedbackPolicy, raw_ranked: list[dict[str, Any]] | None = None, prior: dict[str, Any] | None = None, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    """Iterative residual-aware discovery. All revisions use train/inner validation only."""
    ledger = FeedbackLedger(); candidates = {}; rounds = []
    fallback = fallback or baseline
    fallback_id = fallback.get("spec", {}).get("id", "fixed_pls")
    baseline_pred = fallback["validation_predictions"]
    oof, oof_folds = oof_predictions(train, base_names, "pls8", policy.oof_splits)
    ranked = residual_ranking(train, dynamic_names, oof, policy.feature_expand_k)
    raw = raw_ranked or rank_features(train, dynamic_names)[:policy.feature_expand_k]
    prior = prior or {}
    demote = set(prior.get("demote_features", []))
    if demote and len(ranked) > policy.feature_top_k:
        ranked = sorted(ranked, key=lambda r: (r["feature"] in demote, -r["abs_correlation"], r["feature"]))
    top = [r["feature"] for r in ranked[:policy.feature_top_k]]
    expanded = [r["feature"] for r in ranked[:policy.feature_expand_k]]
    raw_top = [r["feature"] for r in raw[:policy.feature_top_k]]
    def cap(names): return list(dict.fromkeys([*base_names, *names]))[:policy.max_feature_count]
    ledger.record("diagnose", split="training_oof", baseline="fixed_pls", fallback=fallback_id, oof_folds=oof_folds, residual_top=top, raw_top=raw_top, prior_events=prior.get("event_count", 0), demoted_features=sorted(demote))
    if not top:
        ledger.record("stop", reason="no_residual_information", next_action="keep_baseline")
        return {"candidates": {}, "rounds": [], "ledger": ledger.to_dict(), "selected_id": fallback_id, "raw_best_id": fallback_id, "fallback_id": fallback_id, "gate": {"decision": "keep_baseline", "reasons": ["no_residual_information"]}, "residual_ranking": ranked, "raw_ranking": raw, "oof_folds": oof_folds}
    # Round 1: residual-driven feature revision versus raw-target ranking.
    candidates["F1_residual_ridge"] = _fit_linear(train, val, cap(top), "ridge10", "F1_residual_ridge")
    candidates["F1_residual_pls"] = _fit_linear(train, val, cap(top), "pls8", "F1_residual_pls")
    candidates["F0_raw_rank_ridge"] = _fit_linear(train, val, cap(raw_top), "ridge10", "F0_raw_rank_ridge")
    rounds.append({"round": 1, "hypothesis": "H_residual_information", "features": top, "candidates": ["F1_residual_ridge", "F1_residual_pls", "F0_raw_rank_ridge"]})
    ledger.record("round", round=1, hypothesis="H_residual_information", features=top, action="fit_residual_ranked_models", split="inner_validation")
    # Round 2: train residual correction using OOF residuals only; weights are selected on inner validation.
    finite = np.isfinite(oof); residual_features = top
    if policy.max_rounds >= 2:
        residual_model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("scaler", StandardScaler()), ("model", Ridge(alpha=10.0))])
        residual_model.fit(train.loc[finite, residual_features], train.target.to_numpy()[finite] - oof[finite])
        for weight in policy.hybrid_weights:
            hybrid = ResidualHybrid(baseline["model"], base_names, residual_model, residual_features, weight)
            pred = hybrid.predict(val); cid = f"F2_hybrid_w{int(round(weight * 100))}"
            candidates[cid] = {"id": cid, "model": hybrid, "features": cap(residual_features), "validation_predictions": pred, "validation": _safe_metrics(val.target.to_numpy(), pred), "weight": weight}
        rounds.append({"round": 2, "hypothesis": "H_residual_correction", "features": residual_features, "candidates": [k for k in candidates if k.startswith("F2_")]})
        ledger.record("round", round=2, hypothesis="H_residual_correction", features=residual_features, action="fit_oof_residual_hybrid", split="training_oof_then_inner_validation")
    # Round 3: expand only if prior revisions failed the stability gate; otherwise preserve the winner.
    if policy.max_rounds >= 3:
        prior = min((c for c in candidates.values() if c["id"] != "F0_raw_rank_ridge"), key=lambda c: c["validation"]["rmse"] if c["validation"]["rmse"] is not None else float("inf"))
        prior_gate = gate_candidate(val.target.to_numpy(), prior["validation_predictions"], baseline_pred, policy)
        if not prior_gate["accepted"] and len(expanded) > len(top):
            candidates["F3_expanded_ridge"] = _fit_linear(train, val, cap(expanded), "ridge10", "F3_expanded_ridge")
            rounds.append({"round": 3, "hypothesis": "H_expand_residual_features", "features": expanded, "candidates": ["F3_expanded_ridge"]})
            ledger.record("round", round=3, hypothesis="H_expand_residual_features", features=expanded, action="expand_after_failed_gate", split="inner_validation")
        else:
            rounds.append({"round": 3, "hypothesis": "H_keep_revision", "features": top, "candidates": []})
            ledger.record("round", round=3, hypothesis="H_keep_revision", action="preserve_prior_revision", split="inner_validation")
    for cid, c in candidates.items():
        c["gate"] = gate_candidate(val.target.to_numpy(), c["validation_predictions"], baseline_pred, policy)
        ledger.record("evaluate", candidate=cid, split="inner_validation", rmse=c["validation"]["rmse"], baseline_rmse=fallback["validation"]["rmse"], gate=c["gate"])
    eligible = [c for c in candidates.values() if c["id"] != "F0_raw_rank_ridge" and c["gate"]["accepted"]]
    selected = min(eligible, key=lambda c: (c["validation"]["rmse"], len(c["features"]), c["id"])) if eligible else None
    raw_best = min(candidates.values(), key=lambda c: (c["validation"]["rmse"] if c["validation"]["rmse"] is not None else float("inf"), len(c["features"]), c["id"]))
    ledger.record("freeze", selected=selected["id"] if selected else fallback_id, raw_best=raw_best["id"], holdout_used=False, next_action="independent_holdout_evaluation")
    return {"candidates": candidates, "rounds": rounds, "ledger": ledger.to_dict(), "selected_id": selected["id"] if selected else fallback_id, "raw_best_id": raw_best["id"], "fallback_id": fallback_id, "gate": selected["gate"] if selected else {"decision": "keep_baseline", "reasons": ["no_candidate_passed_feedback_gate"]}, "residual_ranking": ranked, "raw_ranking": raw, "oof_folds": oof_folds}
