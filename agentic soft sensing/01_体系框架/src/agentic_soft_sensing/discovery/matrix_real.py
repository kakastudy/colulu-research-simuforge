"""Nested real-data E2/E3/E6/E7/E8 comparisons; original outer test stays sealed."""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import KNNImputer
from sklearn.preprocessing import StandardScaler

from ..config import load_yaml
from ..data.features import build_mendeley_features
from ..evaluation.metrics import metrics
from ..lifecycle.strategies import OnlineResidualModel, release_ends
from ..models.baselines import predict_flat
from ..provenance import sha256
from .automl import fit_automl
from .contracts import Budget, CandidateSpec
from .diagnosis import diagnose_real
from .data_isolation import load_development_mendeley
from .experiments import _select, build_feature_sets
from .features import PROCESS_FEATURES, build_dynamic_features, rank_features
from .models import fit_candidate, fixed_specs
from .reliability import calibration_radius, interval_coverage
from .workflow import independent_gate


def _mean(rows: list[dict[str, Any]], split: str, key: str) -> dict[str, Any]:
    values = [r[split][key] for r in rows if r.get(split) and r[split].get(key) is not None]
    return {"mean": float(np.mean(values)) if values else None, "std": float(np.std(values)) if values else None, "n": len(values), "seeds": [r["seed"] for r in rows if r.get(split) and r[split].get(key) is not None]}


def _candidate(spec_id: str, features: list[str], model: str, train: pd.DataFrame, val: pd.DataFrame, seed: int = 42) -> dict[str, Any]:
    spec = CandidateSpec(spec_id, "nested", model, {}, "matrix")
    return fit_candidate(spec, train, val, features, seed)


def _evaluate(rows: list[dict[str, Any]], holdout: pd.DataFrame) -> list[dict[str, Any]]:
    for row in rows:
        pred = predict_flat(row["model"], holdout[row["feature_names"]])
        row["holdout"] = metrics(holdout.target.to_numpy(), pred)
        row["holdout_predictions"] = pred
    return rows


def _safe_row(row: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in row.items() if k not in ("model", "validation_predictions", "holdout_predictions")}
    return out


def _selection(ids: list[str], results: dict[str, list[dict[str, Any]]], baseline: str, margin: float) -> dict[str, Any]:
    available = [x for x in ids if x in results and results[x]]
    return _select(available, results, baseline, margin)


def _summary(selection: dict[str, Any]) -> dict[str, Any]:
    rows = selection["selected_rows"]
    return {"selected_id": selection["selected_id"], "best_id": selection["best_id"], "baseline_id": selection["baseline_id"], "reason": selection["reason"], "validation_rmse": _mean(rows, "validation", "rmse"), "holdout_rmse": _mean(rows, "holdout", "rmse"), "holdout_r2": _mean(rows, "holdout", "r2"), "feature_count": rows[0]["feature_count"], "seeds": [r["seed"] for r in rows]}


def _raw_best(ids: list[str], results: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    available = [x for x in ids if x in results and results[x]]
    best = min(available, key=lambda x: (_mean(results[x], "validation", "rmse")["mean"], results[x][0]["feature_count"], x))
    return {"selected_id": best, "selected_rows": results[best], "best_id": best, "baseline_id": None, "reason": "raw_validation_winner_no_gate"}


def _mask(frame: pd.DataFrame, feature_names: list[str], sensor: str, fraction: float, seed: int) -> pd.DataFrame:
    out = frame[feature_names].copy(); rng = np.random.default_rng(seed)
    columns = [n for n in feature_names if n.endswith(f"__{sensor}")]
    if not columns:
        return out
    mask = rng.random(len(out)) < fraction
    out.loc[mask, columns] = np.nan
    return out


def _knn(train: pd.DataFrame, feature_names: list[str], reference_rows: int = 1000) -> tuple[StandardScaler, KNNImputer]:
    scaler = StandardScaler().fit(train[feature_names])
    reference = train.iloc[np.linspace(0, len(train) - 1, min(reference_rows, len(train)), dtype=int)]
    imputer = KNNImputer(n_neighbors=5, weights="distance").fit(scaler.transform(reference[feature_names]))
    return scaler, imputer


def _knn_transform(frame: pd.DataFrame, feature_names: list[str], scaler: StandardScaler, imputer: KNNImputer) -> pd.DataFrame:
    values = scaler.transform(frame[feature_names]); filled = scaler.inverse_transform(imputer.transform(values))
    out = pd.DataFrame(filled, columns=feature_names, index=frame.index)
    observed = frame[feature_names].notna()
    return out.where(~observed, frame[feature_names])


def _e6_real(train: pd.DataFrame, val: pd.DataFrame, holdout: pd.DataFrame, model_row: dict[str, Any], seed: int) -> dict[str, Any]:
    features = model_row["feature_names"]; model = model_row["model"]
    clean = predict_flat(model, holdout[features])
    val_mask = _mask(val, features, "Th", .20, seed); hold_mask = _mask(holdout, features, "Th", .20, seed)
    scaler, knn = _knn(train, features)
    val_knn = _knn_transform(val_mask, features, scaler, knn); hold_knn = _knn_transform(hold_mask, features, scaler, knn)
    val_median = predict_flat(model, val_mask); val_knn_pred = predict_flat(model, val_knn)
    choose_knn = _rmse(val.target.to_numpy(), val_knn_pred) < _rmse(val.target.to_numpy(), val_median) * .995
    direct = predict_flat(model, hold_mask); knn_pred = predict_flat(model, hold_knn)
    reconstruction = holdout[features].copy(); reconstruction_baseline = holdout[features].copy(); reconstructed = 0; reconstruction_feature = None; reconstruction_dependencies = []
    if "diff6h__Th" in features and "latest__Th" in features and "lag6h__Th" in features:
        reconstruction_feature = "diff6h__Th"; reconstruction_dependencies = ["latest__Th", "lag6h__Th"]
        reconstruction[reconstruction_feature] = np.nan; reconstruction_baseline[reconstruction_feature] = np.nan
        available = reconstruction[reconstruction_dependencies].notna().all(axis=1)
        reconstruction.loc[available, reconstruction_feature] = reconstruction.loc[available, "latest__Th"] - reconstruction.loc[available, "lag6h__Th"]
        reconstructed = int(available.sum())
    elif "pressure_balance_residual" in features and all(n in features for n in ("latest__dP", "latest__dPu", "latest__dPl")):
        reconstruction_feature = "pressure_balance_residual"; reconstruction_dependencies = ["latest__dP", "latest__dPu", "latest__dPl"]
        reconstruction[reconstruction_feature] = np.nan; reconstruction_baseline[reconstruction_feature] = np.nan
        available = reconstruction[reconstruction_dependencies].notna().all(axis=1)
        reconstruction.loc[available, reconstruction_feature] = reconstruction.loc[available, "latest__dP"] - reconstruction.loc[available, "latest__dPu"] - reconstruction.loc[available, "latest__dPl"]
        reconstructed = int(available.sum())
    reconstructed_pred = predict_flat(model, reconstruction)
    reconstruction_baseline_pred = predict_flat(model, reconstruction_baseline)
    added = holdout[features].copy(); added["extra_sensor"] = np.random.default_rng(seed).normal(size=len(added))
    added_pred = predict_flat(model, added[features])
    return {"source_candidate": model_row["spec"]["id"], "source_features": len(features), "mask": {"sensor": "Th", "fraction": .20, "seed": seed, "columns": [n for n in features if n.endswith("__Th")]}, "methods": {"clean": metrics(holdout.target.to_numpy(), clean), "T1_direct_median": metrics(holdout.target.to_numpy(), direct), "M2_KNN": metrics(holdout.target.to_numpy(), knn_pred), "capability_planner": metrics(holdout.target.to_numpy(), knn_pred if choose_knn else direct), "feature_reconstruction_baseline": metrics(holdout.target.to_numpy(), reconstruction_baseline_pred), "feature_reconstruction": metrics(holdout.target.to_numpy(), reconstructed_pred), "input_addition": metrics(holdout.target.to_numpy(), added_pred)}, "planner_selection": "M2_KNN" if choose_knn else "T1_direct_median", "validation_rmse": {"median": _rmse(val.target.to_numpy(), val_median), "knn": _rmse(val.target.to_numpy(), val_knn_pred)}, "reconstructed_rows": reconstructed, "reconstruction_feature": reconstruction_feature, "reconstruction_dependencies": reconstruction_dependencies, "scope": "same-device controlled missing/addition/reconstruction on nested holdout; no cross-device claim"}


def _rmse(y, pred) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(pred)) ** 2)))


def _e7_real(train: pd.DataFrame, val: pd.DataFrame, holdout: pd.DataFrame, base_row: dict[str, Any], lag: int, seed: int) -> dict[str, Any]:
    features = base_row["feature_names"]; base = base_row["model"]
    radius = calibration_radius(val.target.to_numpy(), base_row["validation_predictions"])
    cfg = load_yaml("phase5.yaml")["phase5"]
    online = OnlineResidualModel(base, train, features, cfg, seed)
    static = predict_flat(base, holdout[features]); y = holdout.target.to_numpy(); n = len(holdout); start = int(n * .50); end = int(n * .75)
    online_pred = np.zeros(n); ungated = static.copy(); gated = static.copy(); shadow = static.copy(); candidate = static.copy(); candidate[start:] -= .8
    val_releases = pd.to_datetime(val.target_time).to_numpy(dtype="datetime64[ns]") + np.timedelta64(lag, "m")
    hold_ends = release_ends(holdout, lag)
    val_ptr = 0; hold_ptr = 0; active = False; rollback_at = None; released = deque(maxlen=30); wrong_deployments = 0
    for i in range(n):
        origin = pd.to_datetime(holdout.origin_time.iloc[i]).to_datetime64()
        val_end = int(np.searchsorted(val_releases, origin, side="right"))
        if val_end > val_ptr:
            for j in range(val_ptr, val_end): online.update(val.iloc[[j]][features], val.target.iloc[j:j + 1].to_numpy())
            val_ptr = val_end
        hold_end = min(i, int(hold_ends[i]))
        if hold_end > hold_ptr:
            for j in range(hold_ptr, hold_end):
                online.update(holdout.iloc[[j]][features], y[j:j + 1]); released.append((j, y[j], static[j], candidate[j]))
            hold_ptr = hold_end
        online_pred[i] = online.predict(holdout.iloc[[i]][features])[0]
        if i == start: active = True; wrong_deployments = 1
        if active and rollback_at is None and len(released) >= 20:
            vals = list(released); c = _rmse([v[1] for v in vals], [v[3] for v in vals]); s = _rmse([v[1] for v in vals], [v[2] for v in vals])
            if c > s * 1.10: rollback_at = i; active = False
        ungated[i] = candidate[i] if i >= start else static[i]
        gated[i] = candidate[i] if active else static[i]
    methods = {"static": static, "S3_online_residual": online_pred, "ungated_wrong_update": ungated, "shadow_only": shadow, "gated": gated}
    result = {name: metrics(y, pred) for name, pred in methods.items()}
    for name, m in result.items():
        m.update({"availability": float(np.isfinite(methods[name]).mean()), "interval_coverage": interval_coverage(y, methods[name], radius), "interval_radius": radius, "interval_nominal": .95, "interval_calibration_split": "inner chronological validation residuals", "candidate_coverage": float(np.mean(methods[name] != static)) if name in ("ungated_wrong_update", "shadow_only", "gated") else 0.0, "unsafe_output_rate": float(np.mean((methods[name] < 0) | (methods[name] > 5))), "update_benefit": result["static"]["rmse"] - m["rmse"]})
    shadow_candidate = metrics(y, candidate); shadow_candidate.update({"interval_coverage": interval_coverage(y, candidate, radius), "interval_radius": radius, "interval_nominal": .95})
    return {"base_candidate": base_row["spec"]["id"], "release_lag_minutes": lag, "event_start": start, "event_end": end, "methods": result, "gate": {"rollback_at": rollback_at, "rollback_success": bool(rollback_at is not None and np.allclose(gated[rollback_at:], static[rollback_at:])), "wrong_update_rate": float(wrong_deployments), "shadow_wrong_update_rate": 0.0, "ungated_wrong_update_rate": 1.0, "wrong_live_fraction": float(np.mean(gated != static)), "proposals": 1, "wrong_deployments": wrong_deployments, "min_monitor_rows": 20, "degradation_threshold": .10}, "online_updates": online.updates, "shadow_candidate": shadow_candidate, "scope": "same-device nested real holdout; wrong update is controlled injection, not a field event"}


def _folds(frame: pd.DataFrame, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    n = len(frame); folds = []
    for item in cfg.get("folds", []):
        a = int(n * float(item["train_end"])); b = int(n * float(item["validation_end"])); c = int(n * float(item["holdout_end"]))
        if not (0 < a < b < c <= n): raise ValueError("Invalid nested fold boundaries")
        train = frame.iloc[:a].copy(); val = frame.iloc[a:b].copy(); hold = frame.iloc[b:c].copy()
        if train.target_time.max() >= val.target_time.min() or val.target_time.max() >= hold.target_time.min(): raise ValueError("Nested fold overlap")
        folds.append({"id": item["id"], "train": train, "validation": val, "holdout": hold, "summary": {"train": {"rows": len(train), "start": str(train.target_time.min()), "end": str(train.target_time.max())}, "validation": {"rows": len(val), "start": str(val.target_time.min()), "end": str(val.target_time.max())}, "holdout": {"rows": len(hold), "start": str(hold.target_time.min()), "end": str(hold.target_time.max())}}})
    return folds


def _common_target_times(bundle, lags: list[int], cfg: dict[str, Any]) -> np.ndarray:
    """Common eligible target timestamps, using timestamp metadata only (no Si values)."""
    process = bundle.process.sort_values("dt")["dt"].to_numpy(dtype="datetime64[ns]")
    labels = bundle.labels.sort_values("dt")["dt"].to_numpy(dtype="datetime64[ns]")
    horizon = int(cfg.get("horizon_minutes", 60)); sensor_delay = int(cfg.get("sensor_delay_minutes", 0))
    history = int(cfg.get("history_window_hours", 6)); min_sensor = int(cfg.get("min_sensor_rows", 6)); min_labels = int(cfg.get("min_released_labels", 3))
    origins = labels - np.timedelta64(horizon, "m"); cutoff = origins - np.timedelta64(sensor_delay, "m")
    end = np.searchsorted(process, cutoff, side="right"); start = np.searchsorted(process, cutoff - np.timedelta64(history, "h"), side="right")
    eligible = (end > 0) & (end - start >= min_sensor)
    for lag in lags:
        released = np.searchsorted(labels + np.timedelta64(lag, "m"), origins, side="right")
        eligible &= released >= min_labels
    return labels[eligible]


def run_real_matrix(data_root: Path, cfg: dict[str, Any], output: Path, backend: str = "auto") -> dict[str, Any]:
    lags = [int(x) for x in cfg.get("release_lags", [0, 120])]
    bundle, common, cutoff, isolation = load_development_mendeley(data_root, lags, cfg); data_hash = sha256(bundle.raw_files["first"]); outer_train_end = isolation["development_targets"]; common_train = set(common[:outer_train_end])
    base_results = {lag: build_mendeley_features(bundle, horizon_minutes=60, sensor_delay_minutes=0, label_release_lag_minutes=lag, history_window_hours=6, min_sensor_rows=6, min_released_labels=3) for lag in lags}
    matrix_cfg = cfg.get("matrix", {}); seeds = [int(x) for x in matrix_cfg.get("seeds", [42, 43, 44])]; budget = Budget(**cfg.get("budget", {})); margin = float(cfg.get("gate", {}).get("min_validation_improvement", .005))
    rows = []; all_candidates = []; e6_rows = []; e7_rows = []; assets = []; traces = []; feature_stability = []
    for lag in lags:
        base = base_results[lag]; dynamic = build_dynamic_features(bundle, base, cfg.get("feature", {})); frame = pd.concat([base.frame, dynamic], axis=1); frame = frame[frame.target_time.isin(common_train)].sort_values("target_time").reset_index(drop=True)
        if len(frame) != outer_train_end: raise ValueError("Common training targets differ from timestamp-only boundary")
        development = frame.copy(); outer_excluded = len(common) - outer_train_end
        folds = _folds(development, matrix_cfg)
        fold_top = []
        for fold in folds:
            train, val, hold = fold["train"], fold["validation"], fold["holdout"]; dynamic_names = list(dynamic.columns); base_names = base.feature_names
            fixed = {}; results = {}
            for spec in fixed_specs():
                row = fit_candidate(spec, train, val, base_names, 42); fixed[spec.id] = row; results[spec.id] = [row]
            fixed_best = min(fixed, key=lambda k: (fixed[k]["validation"]["rmse"], k))
            diagnosis = diagnose_real(train, val, base_names, dynamic_names, fixed["fixed_pls"]["validation_predictions"], {**cfg.get("feature", {}), **cfg.get("process", {})})
            ranked = rank_features(train, dynamic_names, min_nonmissing=float(cfg.get("feature", {}).get("min_nonmissing", .8)))
            fold_top.append([r["feature"] for r in ranked[:20]])
            sets = build_feature_sets(base_names, dynamic_names, ranked, diagnosis["hypotheses"], {**cfg.get("feature", {}), "manual_sensors": cfg.get("process", {}).get("manual_sensors", [])}, budget)
            auto_features = list(dict.fromkeys([*base_names, *[r["feature"] for r in ranked]]))[:budget.max_feature_count]
            no_process = [f for f in sets["agent_union"] if f not in PROCESS_FEATURES]
            feature_sets = {"base": base_names, "manual": sets["manual"], "agent_union": sets["agent_union"], "auto": auto_features, "process": sets["process"], "no_process": no_process}
            for name, features in feature_sets.items():
                results[f"feature_{name}_ridge10"] = [_candidate(f"feature_{name}_ridge10", features, "ridge10", train, val)]
            for name, features in (("base", base_names), ("manual", sets["manual"]), ("agent_union", sets["agent_union"]), ("no_process", no_process)):
                results[f"model_{name}_extra_trees"] = [_candidate(f"model_{name}_extra_trees", features, "extra_trees", train, val, seed) for seed in seeds]
            results["model_agent_union_hist_gradient"] = [_candidate("model_agent_union_hist_gradient", sets["agent_union"], "hist_gradient", train, val, seed) for seed in seeds]
            results["A7_external_automl"] = [fit_automl(train, val, auto_features, seed, float(matrix_cfg.get("automl_seconds", 8))) for seed in seeds]
            for group in results.values():
                for row in group:
                    if "feature_count" not in row: row["feature_count"] = len(row["feature_names"])
                    if "spec" not in row: row["spec"] = {"id": "A7_external_automl", "feature_set": "auto", "model": "flaml", "strategy": "external_automl"}
            agent_ids = ["feature_agent_union_ridge10", "model_agent_union_extra_trees", "model_agent_union_hist_gradient"]
            a0 = _selection(agent_ids, results, fixed_best, margin)
            a1 = _selection(["feature_manual_ridge10", "model_manual_extra_trees"], results, fixed_best, margin)
            a2 = _selection(["feature_base_ridge10", "model_base_extra_trees"], results, fixed_best, margin)
            a3 = {"selected_id": "feature_agent_union_ridge10", "selected_rows": results["feature_agent_union_ridge10"], "best_id": "feature_agent_union_ridge10", "baseline_id": fixed_best, "reason": "model_search_disabled"}
            a4 = _selection(["feature_no_process_ridge10", "model_no_process_extra_trees"], results, fixed_best, margin)
            a5 = _raw_best(agent_ids, results); a5["baseline_id"] = fixed_best
            a8 = {"selected_id": "model_manual_extra_trees", "selected_rows": results["model_manual_extra_trees"], "best_id": "model_manual_extra_trees", "baseline_id": fixed_best, "reason": "fixed_manual_recipe"}
            a9 = {"selected_id": "fixed_pls", "selected_rows": results["fixed_pls"], "best_id": "fixed_pls", "baseline_id": fixed_best, "reason": "no_agent_historical_baseline"}
            auto = {"selected_id": "A7_external_automl", "selected_rows": results["A7_external_automl"], "best_id": "A7_external_automl", "baseline_id": fixed_best, "reason": "external_automl"}
            selections = {"A0_full_agent": a0, "A1_no_diagnosis": a1, "A2_no_feature_discovery": a2, "A3_no_model_search": a3, "A4_no_process_knowledge": a4, "A5_no_validator": a5, "A7_external_automl": auto, "A8_fixed_rules": a8, "A9_no_agent": a9}
            feature_ids = [f"feature_{n}_ridge10" for n in ("base", "manual", "auto", "agent_union", "process")]
            feature_winner = min(feature_ids, key=lambda x: (results[x][0]["validation"]["rmse"], results[x][0]["feature_count"], x))
            selected_ids = set([fixed_best, "fixed_pls", feature_winner, *[s["selected_id"] for s in selections.values()]])
            for cid in selected_ids:
                _evaluate(results[cid], hold)
            for cid in feature_ids:
                if cid not in selected_ids: _evaluate(results[cid], hold)
            gate_candidate = {"validation": {"rmse": _mean(a0["selected_rows"], "validation", "rmse")["mean"]}, "validation_predictions": np.concatenate([r["validation_predictions"] for r in a0["selected_rows"]])}
            gate = independent_gate(gate_candidate, fixed[fixed_best], cfg.get("gate", {}))
            raw_gate_candidate = {"validation": {"rmse": _mean(a5["selected_rows"], "validation", "rmse")["mean"]}, "validation_predictions": np.concatenate([r["validation_predictions"] for r in a5["selected_rows"]])}
            raw_gate = independent_gate(raw_gate_candidate, fixed[fixed_best], cfg.get("gate", {}))
            e6 = _e6_real(train, val, hold, results["model_manual_extra_trees"][0], 42)
            agent_e6 = _e6_real(train, val, hold, a0["selected_rows"][0], 42)
            e6["agent_asset_e6"] = agent_e6
            e7 = _e7_real(train, val, hold, fixed["fixed_pls"], lag, 42)
            e6_rows.append({"release_lag_minutes": lag, "fold": fold["id"], **e6})
            e7_rows.append({"release_lag_minutes": lag, "fold": fold["id"], **e7})
            summaries = {name: _summary(sel) for name, sel in selections.items()}
            summaries["A6_no_transfer_planning"] = {"source": "E6 controlled missing; same A0 E3 asset", "source_candidate": agent_e6["source_candidate"], "holdout_rmse": agent_e6["methods"]["T1_direct_median"]["rmse"], "capability_planner_rmse": agent_e6["methods"]["capability_planner"]["rmse"], "planner_selection": agent_e6["planner_selection"]}
            summaries["A5_no_validator"]["would_gate"] = raw_gate
            rows.append({"release_lag_minutes": lag, "fold": fold["id"], "split": fold["summary"], "fixed_best_id": fixed_best, "feature_winner": feature_winner, "feature_sets": {k: len(v) for k, v in feature_sets.items()}, "feature_metrics": {cid: {"validation": results[cid][0]["validation"], "holdout": results[cid][0]["holdout"]} for cid in feature_ids}, "strategies": summaries, "gate": gate, "diagnosis": diagnosis, "backend": backend})
            for cid, group in results.items():
                for row in group:
                    all_candidates.append({"release_lag_minutes": lag, "fold": fold["id"], "candidate_id": cid, **_safe_row(row)})
            representative = a0["selected_rows"][0]
            artifact_dir = output / "artifacts" / f"lag_{lag}" / fold["id"]; artifact_dir.mkdir(parents=True, exist_ok=True)
            artifact = artifact_dir / "agent_selected.joblib"; joblib.dump({"model": representative["model"], "feature_names": representative["feature_names"], "spec": representative["spec"], "seed": representative["seed"]}, artifact)
            assets.append({"capability_id": f"mendeley_nested_lag_{lag}_{fold['id']}", "version": "2.0.0-matrix", "observation": {"asset_id": "evraz_zsmk_blast_furnace", "release_lag_minutes": lag, "scope": "same-device nested development holdout", "split": fold["summary"]}, "feature": {"names": representative["feature_names"], "count": len(representative["feature_names"]), "registry_version": "2.0.0"}, "model": {"candidate_id": representative["spec"]["id"], "seed": representative["seed"], "artifact": {"path": str(artifact.relative_to(output)), "sha256": sha256(artifact)}}, "operator": {"version": "2.0.0", "causal": True}, "process_knowledge": {"industrial_causality_validated": False}, "strategy": {"fallback": fixed_best, "gate": gate, "deployment_allowed": False}, "evidence": {"validation": representative["validation"], "holdout": representative.get("holdout"), "outer_test_accessed": False, "cross_device_validated": False}})
            traces.append({"release_lag_minutes": lag, "fold": fold["id"], "roles": ["data_intelligence", "predictability", "process_knowledge", "feature_discovery", "model_architect", "capability", "adaptation", "runtime", "independent_validator"], "backend": backend, "selection_locked_before_holdout": True, "outer_test_accessed": False, "selected": a0["selected_id"], "gate": gate})
        if len(fold_top) >= 2:
            feature_stability.append({"release_lag_minutes": lag, "top20_jaccard": len(set(fold_top[0]) & set(fold_top[1])) / len(set(fold_top[0]) | set(fold_top[1])) if set(fold_top[0]) | set(fold_top[1]) else None, "folds": fold_top})
        if outer_excluded:
            validation_fraction = float(cfg.get("split", {}).get("validation", .15)); test_fraction = float(cfg.get("split", {}).get("test", .15)); total = validation_fraction + test_fraction
            traces.append({"release_lag_minutes": lag, "outer_validation_rows_sealed": int(outer_excluded * validation_fraction / total), "outer_test_rows_sealed": int(outer_excluded * test_fraction / total), "outer_test_accessed": False, "outer_label_values_materialized": False})
    return {"rows": rows, "candidates": all_candidates, "E6": e6_rows, "E7": e7_rows, "feature_stability": feature_stability, "assets": assets, "trace": traces, "data_sha256": data_hash, "common_targets": len(common), "development_targets": outer_train_end, "development_target_cutoff": str(cutoff), "outer_label_values_materialized": False, "outer_timestamp_metadata_only": True, "isolation": isolation, "outer_split": cfg.get("split", {}), "protocol": "nested expanding folds inside original 70% training; outer validation and final test not evaluated; holdout blocks disjoint", "backend": backend, "scope": "Mendeley single asset; nested same-device time holdouts only; no cross-device or field claim"}
