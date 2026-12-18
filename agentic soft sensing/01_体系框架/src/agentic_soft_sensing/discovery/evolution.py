"""2.1 feedback evolution: real nested and controlled synthetic experiments."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ..config import DEFAULT_DATA_ROOT, PROJECT_ROOT, load_yaml
from ..data.features import build_mendeley_features
from ..evaluation.metrics import metrics
from ..lifecycle.strategies import release_ends
from ..models.baselines import predict_flat
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from .admission import AdmissionPolicy, replay_admission
from .automl import available as automl_available, fit_automl, version as automl_version
from .contracts import Budget, CandidateSpec
from .diagnosis import diagnose_real
from .data_isolation import load_development_mendeley
from .evolution_stats import real_statistics
from .experiments import _select, build_feature_sets
from .features import build_dynamic_features, rank_features
from .feedback import FeedbackPolicy, select_stable_fallback
from .feedback_workflow import run_feedback_workflow
from .knowledge import KnowledgeStore
from .matrix_real import _folds
from .models import fit_candidate, fixed_specs
from .reliability import calibration_radius, interval_coverage
from .simulation import simulate_known_truth


COMPARISONS = [("F3_feedback", "A9_fixed_PLS"), ("F3_feedback", "B0_strongest_fixed"), ("F3_feedback", "B1_stable_fixed"), ("F3_feedback", "A0_2.0"), ("F3_feedback", "A8_fixed_rules"), ("F3_feedback", "F0_raw_rank"), ("F1_residual", "F0_raw_rank"), ("F2_hybrid", "F0_raw_rank"), ("F3_feedback", "A7_FLAML")]


def _safe_candidate(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in ("model", "validation_predictions", "holdout_predictions", "test_predictions")}


def _fit(train: pd.DataFrame, val: pd.DataFrame, features: list[str], cid: str, model: str, seed: int = 42) -> dict[str, Any]:
    return fit_candidate(CandidateSpec(cid, "feedback", model, {}, "evolution"), train, val, features, seed)


def _predict(row: dict[str, Any], frame: pd.DataFrame) -> np.ndarray:
    features = row.get("feature_names", row.get("features", []))
    return predict_flat(row["model"], frame[features]) if features else row["model"].predict(frame)


def _mean(rows: list[dict[str, Any]], split: str, key: str) -> float:
    values = [r[split][key] for r in rows if r.get(split) and r[split].get(key) is not None]
    return float(np.mean(values)) if values else None


def _choose(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return min(rows, key=lambda r: (r["validation"]["rmse"] if r["validation"]["rmse"] is not None else float("inf"), len(r.get("features", r.get("feature_names", []))), r.get("id", r.get("spec", {}).get("id", ""))))


def _feedback_methods(state: dict[str, Any], baseline: dict[str, Any], fallback: dict[str, Any], strongest: dict[str, Any] | None = None) -> dict[str, Any]:
    f = state["feedback"]; candidates = f["candidates"]
    methods = {"A9_fixed_PLS": baseline, "B0_strongest_fixed": strongest or fallback, "B1_stable_fixed": fallback, "F3_feedback": state["candidate"]}
    if "F0_raw_rank_ridge" in candidates: methods["F0_raw_rank"] = candidates["F0_raw_rank_ridge"]
    r1 = [c for k, c in candidates.items() if k.startswith("F1_")]; r2 = [c for k, c in candidates.items() if k.startswith("F2_")]
    if r1: methods["F1_residual"] = _choose(r1)
    if r2: methods["F2_hybrid"] = _choose(r2)
    if "F3_expanded_ridge" in candidates: methods["F3_expanded"] = candidates["F3_expanded_ridge"]
    return methods


def _runtime_real(train: pd.DataFrame, val: pd.DataFrame, hold: pd.DataFrame, baseline: dict[str, Any], lag: int, policy: AdmissionPolicy) -> dict[str, Any]:
    static = _predict(baseline, hold); y = hold.target.to_numpy(); n = len(hold); start = int(n * .50); candidate = static.copy(); candidate[start:] -= .8
    replay = replay_admission(y, static, candidate, release_ends(hold, lag), start, policy)
    radius = calibration_radius(val.target.to_numpy(), baseline["validation_predictions"], .95)
    result = {}
    for name, pred in replay["methods"].items():
        m = metrics(y, pred); m.update({"availability": float(np.isfinite(pred).mean()), "unsafe_output_rate": float(np.mean((pred < 0) | (pred > 5))), "interval_coverage": interval_coverage(y, pred, radius), "interval_radius": radius, "interval_nominal": .95, "candidate_coverage": float(np.mean(pred != static)) if name != "static" else 0.0})
        result[name] = m
    result["candidate_counterfactual"] = metrics(y, candidate); result["candidate_counterfactual"].update({"unsafe_output_rate": float(np.mean((candidate < 0) | (candidate > 5))), "interval_coverage": interval_coverage(y, candidate, radius), "interval_radius": radius})
    return {"release_lag_minutes": lag, "event_start": start, "event_end": int(n * .75), "methods": result, "gate": replay["gate"], "scope": "same-device nested holdout; controlled wrong update -0.8, not field event", "interval_calibration_split": "inner chronological validation residuals", "prediction_time": "origin; target labels released only at target_time + lag; same-row use forbidden"}


def _runtime_synthetic(seeds: list[int], n: int, delays: list[int], policy: AdmissionPolicy) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        for delay in delays:
            rng = np.random.default_rng(seed); x = np.zeros(n)
            for i in range(1, n): x[i] = .82 * x[i - 1] + rng.normal(0, .5)
            lag = np.r_[np.full(3, np.nan), x[:-3]]; y = .75 * lag + rng.normal(0, .08, n); start = int(n * .55); end = int(n * .75)
            train = pd.DataFrame({"x": lag, "target": y}).iloc[10:300].dropna(); from sklearn.linear_model import Ridge
            model = Ridge(alpha=1).fit(train[["x"]], train.target); stable = model.predict(pd.DataFrame({"x": lag}).fillna(0)); candidate = stable.copy(); candidate[start:] -= .8
            releases = np.maximum(0, np.arange(n) - max(delay, 1) + 1)
            wrong = replay_admission(y, stable, candidate, releases, start, policy)
            # A controlled positive candidate: training-time bias is known, then a later bad revision tests rollback.
            biased = stable + .45; good = stable.copy(); good[start:end] = stable[start:end]; good[end:] = stable[end:] + .8
            positive = replay_admission(y, biased, good, releases, start, policy)
            # The baseline for the positive replay is deliberately biased; candidate is a known controlled correction.
            for scenario, replay in (("wrong", wrong), ("good_then_bad", positive)):
                method_metrics = {name: metrics(y[300:], pred[300:]) for name, pred in replay["methods"].items()}
                for name, m in method_metrics.items(): m.update({"candidate_coverage": float(np.mean(replay["methods"][name][300:] != replay["methods"]["static"][300:])), "unsafe_output_rate": float(np.mean((replay["methods"][name][300:] < -5) | (replay["methods"][name][300:] > 5)))})
                gated = replay["methods"]["preflight_gate"]; legacy = replay["methods"]["legacy_gated"]; baseline = replay["methods"]["static"]
                wrong_from = end if scenario == "good_then_bad" else start
                replay["gate"]["wrong_live_rows"] = int(np.sum(gated[wrong_from:] != baseline[wrong_from:])); replay["gate"]["wrong_live_fraction"] = float(np.sum(gated[wrong_from:] != baseline[wrong_from:]) / (n - 300))
                replay["gate"]["legacy_wrong_live_rows"] = int(np.sum(legacy[wrong_from:] != baseline[wrong_from:])); replay["gate"]["legacy_wrong_live_fraction"] = float(np.sum(legacy[wrong_from:] != baseline[wrong_from:]) / (n - 300))
                rows.append({"seed": seed, "label_delay_rows": delay, "effective_label_delay_rows": max(delay, 1), "scenario": scenario, "event_start": start, "event_end": end, "methods": method_metrics, "gate": replay["gate"], "scope": "controlled synthetic only; good_then_bad uses known baseline bias and a later wrong revision; not field safety"})
    return {"rows": rows, "scope": "wrong injection and good-then-bad; causal label delays 0/3/6 rows; zero means next-row minimum"}


def _synthetic_feedback(seeds: list[int], n: int, policy: FeedbackPolicy, backend: str, knowledge: KnowledgeStore) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        for scenario in ("clean", "lag_hidden", "missing_sensor", "sensor_noise", "label_noise", "regime_change"):
            generated = simulate_known_truth(n=n, seed=seed, scenario=scenario); frame = generated["frame"].copy()
            frame["x_mean3"] = frame[["x_current", "x_lag1", "x_lag2"]].mean(axis=1, skipna=True)
            frame["x_mean5"] = frame[["x_current", "x_lag1", "x_lag2", "x_lag3", "x_lag4"]].mean(axis=1, skipna=True)
            frame["x_mean3_lag3"] = frame.x_mean3.shift(3); frame["x_mean3_lag6"] = frame.x_mean3.shift(6)
            train = frame[frame.split == "train"].dropna(subset=["target"]); val = frame[frame.split == "validation"].dropna(subset=["target"]); test = frame[frame.split == "test"].dropna(subset=["target"])
            base = generated["available_features"]; dynamic = [f"x_lag{i}" for i in range(1, 9) if f"x_lag{i}" not in base] + ["x_mean3", "x_mean5", "x_mean3_lag3", "x_mean3_lag6"]
            baseline = _fit(train, val, base, "fixed_pls", "pls8")
            asset = f"synthetic_{scenario}_{seed}"; prior = knowledge.snapshot(asset, train.target_time.max())
            state = run_feedback_workflow(train, val, base, dynamic, baseline, policy, prior, {"min_rows": 100, "min_validation_improvement": policy.min_improvement, "physical_min": -5, "physical_max": 5}, backend=backend, asset_key=asset, fold="synthetic", fallback=baseline)
            methods = _feedback_methods(state, baseline, baseline); fixed_features = list(dict.fromkeys([*base, "x_lag3", "x_lag6"])); methods["A8_fixed_rules"] = _fit(train, val, fixed_features, "A8_fixed_rules", "ridge1")
            method_rows = {}
            for name, row in methods.items():
                pred = _predict(row, test); method_rows[name] = {"validation": row["validation"], "test": metrics(test.target.to_numpy(), pred), "candidate_id": row.get("id", row.get("spec", {}).get("id", name)), "features": row.get("features", row.get("feature_names", []))}
            feedback = state["feedback"]; rows.append({"seed": seed, "scenario": scenario, "truth": generated["truth"]["known_cause"], "methods": method_rows, "selected_id": state["selected_id"], "gate": state["gate"], "rounds": feedback["rounds"], "ledger": feedback["ledger"], "residual_ranking": feedback["residual_ranking"], "raw_ranking": feedback["raw_ranking"], "trace": state["trace"], "backend": state["backend"]})
    return {"rows": rows, "seeds": seeds, "scope": "known-truth synthetic; truth is evaluation-only and never passed to feedback; no industrial or LLM claim"}


def run_real_feedback(data_root: Path, cfg: dict[str, Any], evolution_cfg: dict[str, Any], output: Path, backend: str, knowledge: KnowledgeStore) -> dict[str, Any]:
    lags = [int(x) for x in evolution_cfg.get("release_lags", [0, 120])]
    bundle, common, cutoff, isolation = load_development_mendeley(data_root, lags, cfg); data_hash = sha256(bundle.raw_files["first"]); outer_end = isolation["development_targets"]; common_train = set(common[:outer_end])
    base_results = {lag: build_mendeley_features(bundle, horizon_minutes=60, sensor_delay_minutes=0, label_release_lag_minutes=lag, history_window_hours=6, min_sensor_rows=6, min_released_labels=3) for lag in lags}
    policy = FeedbackPolicy(**evolution_cfg.get("feedback", {})); runtime_cfg = evolution_cfg.get("runtime", {}); admission = AdmissionPolicy(shadow_rows=int(runtime_cfg.get("shadow_rows", 20)), min_improvement=float(runtime_cfg.get("min_improvement", .01)), degradation_tolerance=float(runtime_cfg.get("degradation_tolerance", .10)), cooldown_rows=int(runtime_cfg.get("cooldown_rows", 60)))
    budget = Budget(**cfg.get("budget", {})); margin = float(cfg.get("gate", {}).get("min_validation_improvement", .005)); seeds = [int(x) for x in evolution_cfg.get("seeds", [42, 43, 44])]
    rows = []; predictions = []; runtime = []; candidates = []; traces = []; artifacts = []; snapshots = []
    for lag in lags:
        base = base_results[lag]; dynamic = build_dynamic_features(bundle, base, cfg.get("feature", {})); frame = pd.concat([base.frame, dynamic], axis=1); frame = frame[frame.target_time.isin(common_train)].sort_values("target_time").reset_index(drop=True)
        if len(frame) != outer_end: raise ValueError("Common development targets differ from timestamp-only boundary")
        for fold in _folds(frame, cfg.get("matrix", {})):
            train, val, hold = fold["train"], fold["validation"], fold["holdout"]; dynamic_names = list(dynamic.columns); base_names = base.feature_names
            fixed = {spec.id: fit_candidate(spec, train, val, base_names, 42) for spec in fixed_specs()}; fixed_best = min(fixed, key=lambda k: (fixed[k]["validation"]["rmse"], k)); baseline = fixed["fixed_pls"]; strongest = fixed[fixed_best]; fallback_cfg = evolution_cfg.get("fallback", {}); fallback = select_stable_fallback(fixed, val, float(fallback_cfg.get("min_improvement", .005)), int(fallback_cfg.get("min_block_wins", 4))); fallback_id = fallback["spec"]["id"]
            asset_key = f"mendeley_blast_furnace_lag_{lag}"; knowledge_cutoff = train.target_time.max() + pd.Timedelta(minutes=lag); prior = knowledge.snapshot(asset_key, knowledge_cutoff); snapshots.append({"release_lag_minutes": lag, "fold": fold["id"], "knowledge_cutoff": str(knowledge_cutoff), "prior_event_count": prior["event_count"], "demote_features": prior["demote_features"]})
            state = run_feedback_workflow(train, val, base_names, dynamic_names, baseline, policy, prior, cfg.get("gate", {}), backend=backend, asset_key=asset_key, fold=fold["id"], fallback=fallback)
            feedback = state["feedback"]; methods = _feedback_methods(state, baseline, fallback, strongest)
            diagnosis = diagnose_real(train, val, base_names, dynamic_names, baseline["validation_predictions"], {**cfg.get("feature", {}), **cfg.get("process", {})}); ranked = feedback["raw_ranking"]
            all_ranked = rank_features(train, dynamic_names, min_nonmissing=float(cfg.get("feature", {}).get("min_nonmissing", .8)))
            sets = build_feature_sets(base_names, dynamic_names, all_ranked, diagnosis["hypotheses"], {**cfg.get("feature", {}), "manual_sensors": cfg.get("process", {}).get("manual_sensors", [])}, budget)
            agent_results = {fixed_best: [strongest]}
            agent_results["feature_agent_union_ridge10"] = [_fit(train, val, sets["agent_union"], "feature_agent_union_ridge10", "ridge10")]
            agent_results["model_agent_union_extra_trees"] = [_fit(train, val, sets["agent_union"], "model_agent_union_extra_trees", "extra_trees", seed) for seed in seeds]
            agent_results["model_agent_union_hist_gradient"] = [_fit(train, val, sets["agent_union"], "model_agent_union_hist_gradient", "hist_gradient", seed) for seed in seeds]
            a0 = _select(["feature_agent_union_ridge10", "model_agent_union_extra_trees", "model_agent_union_hist_gradient"], agent_results, fixed_best, margin)
            a8 = [_fit(train, val, sets["manual"], "A8_fixed_rules", "extra_trees", seed) for seed in seeds]
            method_groups = {"A0_2.0": a0["selected_rows"], "A8_fixed_rules": a8}
            if evolution_cfg.get("automl", {}).get("enabled", True):
                if not automl_available(): raise RuntimeError("Evolution AutoML comparator requires FLAML; disable automl.enabled only for a development smoke run")
                auto_features = list(dict.fromkeys([*base_names, *[r["feature"] for r in all_ranked]]))[:budget.max_feature_count]
                method_groups["A7_FLAML"] = [fit_automl(train, val, auto_features, seed, float(evolution_cfg.get("automl", {}).get("seconds", 8))) for seed in seeds]
            for name, group in method_groups.items():
                for row in group: row["seed"] = row.get("seed", 42)
            # The holdout is evaluated only after feedback and comparator selections are frozen.
            frame_pred = pd.DataFrame({"release_lag_minutes": lag, "fold": fold["id"], "target_time": hold.target_time, "origin_time": hold.origin_time, "y_true": hold.target})
            method_rows = {}
            for name, row in methods.items():
                pred = _predict(row, hold); method_rows[name] = {"candidate_id": row.get("id", row.get("spec", {}).get("id", name)), "validation_rmse": row["validation"]["rmse"], "holdout": metrics(hold.target.to_numpy(), pred), "features": row.get("features", row.get("feature_names", [])), "seeds": [row.get("seed", 42)]}; frame_pred[name] = pred
            for name, group in method_groups.items():
                preds = [_predict(row, hold) for row in group]; scores = [metrics(hold.target.to_numpy(), pred) for pred in preds]; representative = preds[0]
                method_rows[name] = {"candidate_id": group[0].get("spec", {}).get("id", name), "validation_rmse": _mean(group, "validation", "rmse"), "holdout": scores[0], "holdout_seed_rmse": [s["rmse"] for s in scores], "holdout_mean_seed_rmse": float(np.mean([s["rmse"] for s in scores])), "representative_seed": group[0]["seed"], "features": group[0].get("feature_names", []), "seeds": [r["seed"] for r in group]}; frame_pred[name] = representative
                for i, row in enumerate(group): frame_pred[f"{name}_seed_{row['seed']}"] = preds[i]
            for cid, candidate in feedback["candidates"].items():
                candidates.append({"release_lag_minutes": lag, "fold": fold["id"], "candidate_id": cid, **_safe_candidate(candidate)})
            for event in state["knowledge_events"]:
                knowledge.upsert(asset_key, fold["id"], event["candidate"], val.target_time.max() + pd.Timedelta(minutes=lag), event["decision"], [f for f in event["features"] if f not in base_names], event["reasons"], {"validation_rmse": event["validation_rmse"], "fallback_id": fallback_id})
            rows.append({"release_lag_minutes": lag, "fold": fold["id"], "split": fold["summary"], "fixed_best_id": fixed_best, "stable_fallback_id": fallback_id, "fallback_policy": fallback_cfg, "methods": method_rows, "selected_id": state["selected_id"], "gate": state["gate"], "rounds": feedback["rounds"], "ledger": feedback["ledger"], "residual_ranking": feedback["residual_ranking"], "raw_ranking": ranked, "oof_folds": feedback["oof_folds"], "backend": state["backend"], "selection_locked_before_holdout": True, "outer_test_accessed": False})
            predictions.append(frame_pred); runtime.append({"release_lag_minutes": lag, "fold": fold["id"], **_runtime_real(train, val, hold, baseline, lag, admission)})
            traces.extend([{ "release_lag_minutes": lag, "fold": fold["id"], **item} for item in state["trace"]])
            artifact_dir = output / "artifacts" / f"lag_{lag}" / fold["id"]; artifact_dir.mkdir(parents=True, exist_ok=True); artifact = artifact_dir / "feedback_selected.joblib"
            selected = state["candidate"]; joblib.dump({"model": selected["model"], "feature_names": selected.get("features", selected.get("feature_names", [])), "candidate_id": state["selected_id"], "seed": selected.get("seed", 42)}, artifact)
            artifacts.append({"release_lag_minutes": lag, "fold": fold["id"], "candidate_id": state["selected_id"], "path": str(artifact.relative_to(output)), "sha256": sha256(artifact)})
    prediction_frame = pd.concat(predictions, ignore_index=True)
    stats = real_statistics(prediction_frame, COMPARISONS, int(evolution_cfg.get("statistics", {}).get("block_days", 7)), int(evolution_cfg.get("statistics", {}).get("bootstrap_resamples", 1000)), int(evolution_cfg.get("statistics", {}).get("bootstrap_seed", 2026)))
    return {"rows": rows, "predictions": prediction_frame, "candidates": candidates, "runtime": runtime, "statistics": stats, "artifacts": artifacts, "trace": traces, "knowledge_snapshots": snapshots, "data_sha256": data_hash, "common_targets": len(common), "development_targets": outer_end, "development_target_cutoff": str(cutoff), "outer_label_values_materialized": False, "outer_timestamp_metadata_only": True, "outer_final_test_accessed": False, "outer_validation_rows_sealed": int((len(common) - outer_end) * .5), "outer_test_rows_sealed": int((len(common) - outer_end) * .5), "isolation": isolation, "scope": "Mendeley single asset; nested same-device holdouts only; outer validation/final test sealed; no cross-device or field claim"}


def run_evolution(data_root: Path = DEFAULT_DATA_ROOT, output: Path | None = None, suite: str = "all", backend: str = "auto") -> dict[str, Any]:
    if suite not in ("all", "real", "synthetic"): raise ValueError("suite must be all, real or synthetic")
    cfg = load_yaml("discovery.yaml")["discovery"]; evolution_cfg = load_yaml("evolution.yaml")["evolution"]; output = output or (PROJECT_ROOT / evolution_cfg.get("output", "reports/upgrade_2_0/evolution")); output.mkdir(parents=True, exist_ok=True)
    knowledge = KnowledgeStore(output / "knowledge.json"); started = time.perf_counter(); real = None; synthetic = None
    if suite in ("all", "real"): real = run_real_feedback(data_root, cfg, evolution_cfg, output, backend, knowledge)
    if suite in ("all", "synthetic"):
        policy = FeedbackPolicy(**evolution_cfg.get("feedback", {})); policy = replace(policy, **evolution_cfg.get("synthetic_feedback", {})); seeds = [int(x) for x in evolution_cfg.get("synthetic_seeds", [101, 102, 103])]; n = int(evolution_cfg.get("synthetic_rows", 1400)); runtime_cfg = evolution_cfg.get("runtime", {}); admission = AdmissionPolicy(shadow_rows=int(runtime_cfg.get("shadow_rows", 20)), min_improvement=float(runtime_cfg.get("min_improvement", .01)), degradation_tolerance=float(runtime_cfg.get("degradation_tolerance", .10)), cooldown_rows=int(runtime_cfg.get("cooldown_rows", 60)), physical_min=-5, physical_max=5)
        synthetic = {"feedback": _synthetic_feedback(seeds, n, policy, backend, knowledge), "runtime": _runtime_synthetic(seeds, 900, [int(x) for x in runtime_cfg.get("label_delays", [0, 3, 6])], admission), "seeds": seeds, "scope": "controlled synthetic/known truth only; no field, cross-device or LLM claim"}
    knowledge_meta = knowledge.save(); manifest = {"run_id": utc_now(), "research_version": evolution_cfg["version"], "suite": suite, "backend": backend, "data_root": str(data_root), "data_sha256": real.get("data_sha256") if real else None, "config_sha256": sha256(PROJECT_ROOT / "configs" / "evolution.yaml"), "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "automl": {"library": "FLAML", "version": automl_version(), "available": automl_available()}, "outer_final_test_accessed": False, "outer_label_values_materialized": False, "selection_protocol": "training OOF residual diagnosis; inner validation gate and block stability; holdout evaluated only after freeze", "policy_revision": evolution_cfg.get("policy_revision", {}), "knowledge": knowledge_meta, "elapsed_seconds": time.perf_counter() - started, "historical_reports_overwritten": False}
    result = {"manifest": manifest, "config": evolution_cfg, "real": real, "synthetic": synthetic}
    write_json(output / "manifest.json", manifest); write_json(output / "evolution_results.json", {**result, "real": {k: v for k, v in real.items() if k != "predictions"} if real else None})
    if real:
        write_json(output / "real_results.json", {k: v for k, v in real.items() if k != "predictions"}); real["predictions"].to_csv(output / "real_predictions.csv.gz", index=False, compression="gzip", float_format="%.12g"); pd.DataFrame(real["statistics"]).to_csv(output / "statistics.csv", index=False); pd.DataFrame(real["candidates"]).to_csv(output / "feedback_candidates.csv", index=False); (output / "trace.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in real["trace"]) + "\n", encoding="utf-8")
    if synthetic: write_json(output / "synthetic_results.json", synthetic)
    return result
