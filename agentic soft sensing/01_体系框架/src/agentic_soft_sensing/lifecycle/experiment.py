import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..adaptation.missingness import process_groups
from ..adaptation.strategies import fit_ridge, predict, training_importance
from ..config import load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..data.splits import chronological_split
from ..evaluation.metrics import metrics
from ..intelligence.diagnosis import causal_residual_signal, fit_diagnosis_stats
from ..provenance import sha256, write_json
from .admission import AdmissionEvidence, AdmissionGate, gate_stress_cases
from .events import drift_metrics, drift_signal, inject_lifecycle_events, propagate_label_history
from .gate import OutputGate
from .manager import LifecycleManager
from .sandbox import Sandbox, sandbox_stress_cases
from .strategies import OnlineResidualModel, fit_candidate, input_quality, model_fingerprint, release_ends, safe_array, shadow_metrics


STRATEGIES = ["S0_static", "S1_periodic", "S2_rule", "S3_online", "S4_shadow", "S5_gated"]


def _release_ends(frame: pd.DataFrame, lag: int) -> np.ndarray:
    return release_ends(frame, lag)


def _history(initial: pd.DataFrame, test: pd.DataFrame, X: pd.DataFrame, y: np.ndarray, boundary: int, lag: int, feature_names: list[str], cfg: dict[str, Any]) -> pd.DataFrame:
    origin = test.origin_time.iloc[boundary]
    columns = feature_names + ["target", "target_time", "origin_time"]
    initial = initial[initial.target_time + pd.Timedelta(minutes=lag) <= origin][columns].copy()
    end = min(boundary, int(_release_ends(test, lag)[boundary]))
    prior = X.iloc[:end].copy().reset_index(drop=True)
    prior["target"] = y[:end]
    prior["target_time"] = test.target_time.iloc[:end].to_numpy()
    prior["origin_time"] = test.origin_time.iloc[:end].to_numpy()
    return pd.concat([initial, prior[columns]], ignore_index=True).iloc[-cfg["history_window_rows"]:].reset_index(drop=True)


def _safe_array(pred: np.ndarray, fallback: np.ndarray, cfg: dict[str, Any]) -> tuple[np.ndarray, list[str], np.ndarray]:
    return safe_array(pred, fallback, cfg)


def _safe_predict(model, X: pd.DataFrame, fallback: np.ndarray, cfg: dict[str, Any]) -> tuple[np.ndarray, list[str], np.ndarray]:
    try:
        pred = predict(model, X)
    except Exception as exc:
        return fallback.copy(), [f"prediction_exception: {type(exc).__name__}: {exc}"], np.ones(len(X), dtype=bool)
    return _safe_array(pred, fallback, cfg)


def _post_horizon(model, previous, X: pd.DataFrame, y: np.ndarray, fallback: np.ndarray, start: int, end: int, interval_q: float | None, cfg: dict[str, Any]) -> dict[str, Any]:
    rows = end - start
    if rows == 0:
        return {"rows": 0, "sufficient": False, "candidate_rmse": None, "candidate_live_rmse": None, "previous_rmse": None, "previous_live_rmse": None, "candidate_unsafe_rate": None, "previous_unsafe_rate": None, "candidate_interval_coverage": None, "wrong_update": None, "wrong_update_live": None}
    try:
        candidate = predict(model, X.iloc[start:end])
    except Exception:
        candidate = np.full(rows, np.nan)
    try:
        old = predict(previous, X.iloc[start:end])
    except Exception:
        old = np.full(rows, np.nan)
    candidate_live, _, candidate_invalid = _safe_array(candidate, fallback[start:end], cfg)
    old_live, _, old_invalid = _safe_array(old, fallback[start:end], cfg)
    def score(pred):
        if len(pred) != rows or not np.isfinite(pred).all():
            return None, None, None
        error = np.abs(y[start:end] - pred)
        return float(np.sqrt(np.mean(error ** 2))), float((error > cfg["error_tolerance"]).mean()), float((error <= interval_q).mean()) if interval_q is not None else None
    candidate_rmse, candidate_unsafe, candidate_coverage = score(candidate)
    candidate_live_rmse, candidate_live_unsafe, candidate_live_coverage = score(candidate_live)
    previous_rmse, previous_unsafe, previous_coverage = score(old)
    previous_live_rmse, previous_live_unsafe, previous_live_coverage = score(old_live)
    sufficient = rows >= cfg["monitor_min_rows"]
    wrong = bool(candidate_rmse is None or previous_live_rmse is None or candidate_rmse > previous_live_rmse) if sufficient else None
    wrong_live = bool(candidate_live_rmse is None or previous_live_rmse is None or candidate_live_rmse > previous_live_rmse) if sufficient else None
    return {"rows": rows, "sufficient": sufficient, "candidate_rmse": candidate_rmse, "candidate_live_rmse": candidate_live_rmse, "previous_rmse": previous_rmse, "previous_live_rmse": previous_live_rmse, "candidate_unsafe_rate": candidate_unsafe, "candidate_live_unsafe_rate": candidate_live_unsafe, "previous_unsafe_rate": previous_unsafe, "previous_live_unsafe_rate": previous_live_unsafe, "candidate_interval_coverage": candidate_coverage, "candidate_live_interval_coverage": candidate_live_coverage, "previous_interval_coverage": previous_coverage, "previous_live_interval_coverage": previous_live_coverage, "candidate_fallback_fraction": float(candidate_invalid.mean()), "previous_fallback_fraction": float(old_invalid.mean()), "wrong_update": wrong, "wrong_update_live": wrong_live, "wrong_update_tolerated": bool(candidate_rmse is None or previous_live_rmse is None or candidate_rmse > previous_live_rmse * (1 + cfg["rollback_degradation"])) if sufficient else None}


def _simulate(strategy: str, train: pd.DataFrame, validation: pd.DataFrame, test: pd.DataFrame, X: pd.DataFrame, y: np.ndarray, base, base_pred: np.ndarray, feature_names: list[str], drift: dict[str, np.ndarray], interval_q: float | None, cfg: dict[str, Any], lag: int, seed: int) -> dict[str, Any]:
    started = time.perf_counter()
    n = len(test); chunk = cfg["chunk_rows"]
    initial = pd.concat([train, validation], ignore_index=True)
    manager = LifecycleManager(base, training_domain={"rows": len(train), "start": str(train.target_time.min()), "end": str(train.target_time.max())})
    online = OnlineResidualModel(base, train, feature_names, cfg, seed) if strategy == "S3_online" else None
    predictions = np.full(n, np.nan); versions = np.full(n, "v0_base", dtype=object); fallback_flags = np.zeros(n, dtype=bool)
    decisions = []; chunk_metrics = []; deployments = []; rollbacks = []; output_fallbacks = []
    update_count = 0; rollback_count = 0; gate_rejections = 0; proposal_rejections = 0; shadow_evaluations = 0; gate_evaluations = 0; sandbox_failures = 0; proposals = 0
    prediction_seconds = 0.0; adaptation_seconds = 0.0; planning_seconds = 0.0; operator_seconds = 0.0; last_proposal = -10**9; last_rollback = -10**9; bad_windows = 0; good_windows = 0; last_deploy_start = None; suppressed_rollback = False
    sandbox = Sandbox(cfg["sandbox_timeout_seconds"], cfg["sandbox_memory_mb"])
    test_release_ends = _release_ends(test, lag)
    validation_releases = pd.to_datetime(validation.target_time).to_numpy(dtype="datetime64[ns]") + np.timedelta64(lag, "m")
    validation_ptr = 0; test_ptr = 0; online_test_updates = 0; online_test_labels = 0; online_validation_updates = 0
    for chunk_index, start in enumerate(range(0, n, chunk)):
        end = min(start + chunk, n)
        if strategy == "S3_online":
            for i in range(start, end):
                origin = pd.to_datetime(test.origin_time.iloc[i]).to_datetime64()
                if cfg["online_warm_start_validation"]:
                    val_end = int(np.searchsorted(validation_releases, origin, side="right"))
                    if val_end > validation_ptr:
                        update_start = time.perf_counter()
                        for index in range(validation_ptr, val_end):
                            online.update(validation.iloc[[index]][feature_names], validation.target.to_numpy()[index:index + 1])
                            online_validation_updates += 1
                        adaptation_seconds += time.perf_counter() - update_start
                        validation_ptr = val_end
                test_end = min(i, int(test_release_ends[i]))
                if test_end > test_ptr:
                    update_start = time.perf_counter()
                    for index in range(test_ptr, test_end):
                        online.update(X.iloc[[index]], y[index:index + 1])
                        online_test_updates += 1; online_test_labels += 1
                    adaptation_seconds += time.perf_counter() - update_start
                    test_ptr = test_end
                pred_start = time.perf_counter()
                try:
                    raw = online.predict(X.iloc[[i]])
                except Exception as exc:
                    raw = base_pred[i:i + 1].copy(); fallback_flags[i] = True
                    output_fallbacks.append({"row": i, "rows": 1, "reasons": [f"prediction_exception: {type(exc).__name__}: {exc}"]})
                prediction_seconds += time.perf_counter() - pred_start
                gate = OutputGate.validate(raw, 1, (cfg["physical_min"], cfg["physical_max"]))
                if not gate.accepted:
                    raw = base_pred[i:i + 1].copy(); fallback_flags[i] = True; output_fallbacks.append({"row": i, "rows": 1, "reasons": list(gate.reasons)})
                predictions[i] = raw[0]; versions[i] = "v0_online"
        else:
            if start > 0 and strategy == "S5_gated" and manager.current_version != manager.stable_version:
                released_end = min(start, int(test_release_ends[start]))
                window = cfg["monitor_window_chunks"] * chunk
                indices = np.arange(max(last_deploy_start, released_end - window), released_end)
                if len(indices) >= cfg["monitor_min_rows"]:
                    active_rmse = float(np.sqrt(np.mean((y[indices] - predictions[indices]) ** 2)))
                    stable_rmse = float(np.sqrt(np.mean((y[indices] - base_pred[indices]) ** 2)))
                    fallback_fraction = float(fallback_flags[indices].mean())
                    degraded = active_rmse > stable_rmse * (1 + cfg["rollback_degradation"]) or fallback_fraction > cfg["rollback_output_fallback_fraction"]
                    bad_windows = bad_windows + 1 if degraded else 0
                    good_windows = good_windows + 1 if not degraded else 0
                    evidence = {"rows": len(indices), "active_rmse": active_rmse, "stable_rmse": stable_rmse, "fallback_fraction": fallback_fraction, "degraded": degraded, "bad_windows": bad_windows, "good_windows": good_windows}
                    decisions.append({"chunk": chunk_index, "action": "monitor", "version": manager.current_version, "evidence": evidence})
                    if bad_windows >= cfg["rollback_persistence_chunks"]:
                        if cfg.get("rollback_enabled", True):
                            failed_model = manager.current; failed_version = manager.current_version
                            manager.rollback("post_deploy_degradation", evidence)
                            rollback_count += 1; last_rollback = chunk_index; last_proposal = chunk_index; bad_windows = 0; good_windows = 0
                            rollbacks.append({"chunk": chunk_index, "start": start, "version": failed_version, "model": failed_model, "evidence": evidence})
                            decisions.append({"chunk": chunk_index, "action": "rollback", "version": manager.current_version, "previous_version": failed_version, "reason": "post_deploy_degradation", "evidence": evidence})
                        elif not suppressed_rollback:
                            suppressed_rollback = True
                            decisions.append({"chunk": chunk_index, "action": "rollback_suppressed", "version": manager.current_version, "reason": "ablation_rollback_disabled", "evidence": evidence})
            if start > 0 and strategy in ("S1_periodic", "S2_rule", "S4_shadow", "S5_gated"):
                planning_start = time.perf_counter()
                previous = slice(max(0, start - chunk), start)
                trigger = float(drift["persistent"][previous].mean()) >= cfg["drift_chunk_fraction"]
                periodic_planner = strategy == "S5_gated" and cfg.get("lifecycle_planner", "drift") == "periodic"
                periodic = (strategy == "S1_periodic" or periodic_planner) and chunk_index % cfg["periodic_every_chunks"] == 0
                cooldown = chunk_index - last_proposal >= cfg["proposal_cooldown_chunks"]
                rollback_cooldown = chunk_index - last_rollback >= cfg["rollback_cooldown_chunks"]
                gated_ready = strategy != "S5_gated" or manager.current_version == manager.stable_version or good_windows >= cfg["rollback_persistence_chunks"]
                propose = (periodic or (strategy in ("S2_rule", "S4_shadow", "S5_gated") and not periodic_planner and trigger)) and cooldown and rollback_cooldown and gated_ready
                planning_seconds += time.perf_counter() - planning_start
                if propose:
                    proposal_start = time.perf_counter(); last_proposal = chunk_index; proposals += 1
                    history = _history(initial, test, X, y, start, lag, feature_names, cfg)
                    fit = history.iloc[:-cfg["shadow_rows"]]
                    shadow = history.iloc[-cfg["shadow_rows"]:]
                    decisions.append({"chunk": chunk_index, "action": "propose", "reason": "periodic" if periodic else "drift_rule", "history_rows": len(history), "fit_rows": len(fit), "shadow_rows": len(shadow)})
                    if len(fit) < cfg["min_fit_rows"]:
                        proposal_rejections += 1
                        if strategy == "S5_gated":
                            gate_rejections += 1
                        decisions.append({"chunk": chunk_index, "action": "reject", "reason": "insufficient_fit_evidence"})
                    else:
                        if strategy in ("S4_shadow", "S5_gated"):
                            result = sandbox.run(fit_candidate, fit, feature_names, cfg["ridge_alpha"])
                            operator_seconds += result.elapsed_seconds
                            if not result.success:
                                sandbox_failures += 1
                                decisions.append({"chunk": chunk_index, "action": "sandbox_failure", "reason": result.error, "sandbox_seconds": result.elapsed_seconds})
                                candidate = None
                            else:
                                candidate = result.value
                        else:
                            fit_start = time.perf_counter(); result = None
                            try:
                                candidate = fit_candidate(fit, feature_names, cfg["ridge_alpha"])
                                fit_seconds = time.perf_counter() - fit_start; operator_seconds += fit_seconds
                                decisions.append({"chunk": chunk_index, "action": "fit", "elapsed_seconds": fit_seconds})
                            except Exception as exc:
                                candidate = None; sandbox_failures += 1
                                decisions.append({"chunk": chunk_index, "action": "fit_failure", "reason": f"{type(exc).__name__}: {exc}"})
                        if candidate is not None:
                            if strategy in ("S1_periodic", "S2_rule"):
                                accepted = True; reasons = []; evidence = {"fit_rows": len(fit), "fit_start": str(fit.target_time.min()), "fit_end": str(fit.target_time.max()), "history_rows": len(history), "trigger": "periodic" if periodic else "drift"}
                            else:
                                if len(shadow) < cfg["min_shadow_rows"]:
                                    accepted = False; reasons = ["insufficient_shadow_evidence"]; evidence = {"rows": len(shadow)}
                                else:
                                    try:
                                        stable_shadow = np.clip(predict(base, shadow[feature_names]), cfg["physical_min"], cfg["physical_max"])
                                        if manager.current_version == manager.stable_version:
                                            current_pred = stable_shadow
                                        else:
                                            current_pred, _, _ = _safe_predict(manager.current, shadow[feature_names], stable_shadow, cfg)
                                    except Exception as exc:
                                        current_pred = np.full(len(shadow), np.nan)
                                        decisions.append({"chunk": chunk_index, "action": "current_prediction_failure", "reason": f"{type(exc).__name__}: {exc}"})
                                    try:
                                        candidate_pred = predict(candidate, shadow[feature_names])
                                    except Exception as exc:
                                        candidate_pred = np.full(len(shadow), np.nan)
                                        decisions.append({"chunk": chunk_index, "action": "candidate_prediction_failure", "reason": f"{type(exc).__name__}: {exc}"})
                                    shadow_start = time.perf_counter()
                                    evidence = shadow_metrics(shadow.target.to_numpy(), current_pred, candidate_pred, interval_q, cfg)
                                    evidence.update(input_quality(shadow[feature_names], feature_names, cfg))
                                    evidence.update({"fit_rows": len(fit), "fit_start": str(fit.target_time.min()), "fit_end": str(fit.target_time.max())})
                                    operator_seconds += time.perf_counter() - shadow_start
                                    shadow_evaluations += 1
                                    if strategy == "S4_shadow":
                                        comparable = evidence["candidate_rmse"] is not None and evidence["current_rmse"] is not None
                                        accepted = bool(comparable and np.isfinite(candidate_pred).all() and evidence["candidate_rmse"] < evidence["current_rmse"])
                                        reasons = [] if accepted else (["invalid_shadow_prediction"] if not comparable else ["no_shadow_improvement"])
                                    elif cfg.get("gate_mode", "independent") == "disabled":
                                        accepted = bool(len(candidate_pred) == len(shadow) and np.isfinite(candidate_pred).all())
                                        reasons = [] if accepted else ["invalid_candidate_output"]
                                    else:
                                        gate_evaluations += 1
                                        gate_start = time.perf_counter()
                                        admission = AdmissionGate(cfg).decide(AdmissionEvidence(evidence["rows"], evidence["current_rmse"], evidence["candidate_rmse"], evidence["current_unsafe_rate"], evidence["candidate_unsafe_rate"], evidence["candidate_interval_coverage"], candidate_pred, evidence["input_missing_fraction"], evidence["input_physical_violations"]))
                                        operator_seconds += time.perf_counter() - gate_start
                                        accepted = admission.accepted; reasons = list(admission.reasons)
                            if accepted:
                                version = f"v{update_count + 1}_{strategy}_{chunk_index}"
                                previous_model = manager.current; previous_version = manager.current_version
                                manager.deploy(candidate, version, evidence)
                                update_count += 1; last_deploy_start = start; bad_windows = 0; good_windows = 0; suppressed_rollback = False
                                deployments.append({"chunk": chunk_index, "start": start, "version": version, "previous_version": previous_version, "model": candidate, "previous_model": previous_model, "evidence": evidence})
                                decisions.append({"chunk": chunk_index, "action": "deploy", "version": version, "previous_version": previous_version, "evidence": evidence, "sandbox_seconds": result.elapsed_seconds if result else None, "sandbox_peak_memory_mb": result.peak_memory_mb if result else None})
                            else:
                                proposal_rejections += 1
                                if strategy == "S5_gated":
                                    gate_rejections += 1
                                manager.reject(f"candidate_{chunk_index}", tuple(reasons))
                                if "human_approval_required" in reasons:
                                    manager.request_human_review(f"candidate_{chunk_index}", "human_approval_required")
                                decisions.append({"chunk": chunk_index, "action": "reject", "reasons": reasons, "evidence": evidence})
                    adaptation_seconds += time.perf_counter() - proposal_start
            pred_start = time.perf_counter()
            if strategy == "S0_static":
                raw = base_pred[start:end].copy(); reasons = []; invalid = np.zeros(end - start, dtype=bool)
            else:
                raw, reasons, invalid = _safe_predict(manager.current, X.iloc[start:end], base_pred[start:end], cfg)
            prediction_seconds += time.perf_counter() - pred_start
            if reasons:
                fallback_flags[start:end] = invalid
                output_fallbacks.append({"chunk": chunk_index, "rows": int(invalid.sum()), "reasons": reasons})
            predictions[start:end] = raw
            versions[start:end] = manager.current_version
        chunk_metric = metrics(y[start:end], predictions[start:end])
        chunk_metric.update({"chunk": chunk_index, "start": start, "end": end, "version": str(versions[start]), "base_rmse": float(np.sqrt(np.mean((y[start:end] - base_pred[start:end]) ** 2))), "unsafe_rate": float((np.abs(y[start:end] - predictions[start:end]) > cfg["error_tolerance"]).mean()), "interval_coverage": float((np.abs(y[start:end] - predictions[start:end]) <= interval_q).mean()) if interval_q is not None else None, "drift_fraction": float(drift["persistent"][start:end].mean())})
        chunk_metrics.append(chunk_metric)
    post_deploy = []
    change_starts = sorted([item["start"] for item in deployments] + [item["start"] for item in rollbacks])
    for item in deployments:
        next_change = min([value for value in change_starts if value > item["start"]] + [n])
        end = min(item["start"] + cfg["monitor_window_chunks"] * chunk, next_change)
        evidence = _post_horizon(item["model"], item["previous_model"], X, y, base_pred, item["start"], end, interval_q, cfg)
        active = _post_horizon(item["model"], item["previous_model"], X, y, base_pred, item["start"], next_change, interval_q, cfg)
        post_deploy.append({"chunk": item["chunk"], "start": item["start"], "end": end, "active_end": next_change, "version": item["version"], "previous_version": item["previous_version"], **evidence, "active_rows": active["rows"], "active_sufficient": active["sufficient"], "active_candidate_rmse": active["candidate_rmse"], "active_candidate_live_rmse": active["candidate_live_rmse"], "active_previous_live_rmse": active["previous_live_rmse"], "active_candidate_fallback_fraction": active["candidate_fallback_fraction"], "active_wrong_update": active["wrong_update"], "active_wrong_update_live": active["wrong_update_live"]})
    rollback_results = []
    for item in rollbacks:
        next_change = min([value for value in change_starts if value > item["start"]] + [n])
        end = min(item["start"] + cfg["monitor_window_chunks"] * chunk, next_change)
        evidence = _post_horizon(base, item["model"], X, y, base_pred, item["start"], end, interval_q, cfg)
        rollback_results.append({"chunk": item["chunk"], "start": item["start"], "end": end, "failed_version": item["version"], "stable_version": manager.stable_version, "rows": evidence["rows"], "sufficient": evidence["sufficient"], "stable_rmse": evidence["candidate_live_rmse"], "failed_candidate_rmse": evidence["previous_rmse"], "failed_candidate_live_rmse": evidence["previous_live_rmse"], "success": bool(evidence["candidate_live_rmse"] <= evidence["previous_rmse"]) if evidence["sufficient"] and evidence["candidate_live_rmse"] is not None and evidence["previous_rmse"] is not None else None})
    evaluated_updates = [item for item in post_deploy if item["sufficient"]]
    wrong_updates = sum(item["wrong_update"] for item in evaluated_updates)
    evaluated_rollbacks = [item for item in rollback_results if item["sufficient"] and item["success"] is not None]
    rollback_success = sum(item["success"] for item in evaluated_rollbacks)
    active_updates = [item for item in post_deploy if item["active_sufficient"]]
    active_wrong_updates = sum(item["active_wrong_update"] for item in active_updates)
    active_wrong_live_updates = sum(item["active_wrong_update_live"] for item in active_updates)
    if online is not None:
        manager.history.append({"action": "online_summary", "version": "v0_online", "fingerprint": model_fingerprint(online), "validation_updates": online_validation_updates, "test_updates": online_test_updates, "test_labels": online_test_labels, "feature_clip_count": online.feature_clip_count, "residual_clip_count": online.residual_clip_count, "correction_clip_count": online.correction_clip_count})
    physical = ((predictions < cfg["physical_min"]) | (predictions > cfg["physical_max"])).mean()
    result = {"strategy": strategy, "metrics": metrics(y, predictions), "unsafe_rate": float((np.abs(y - predictions) > cfg["error_tolerance"]).mean()), "interval_coverage": float((np.abs(y - predictions) <= interval_q).mean()) if interval_q is not None else None, "physical_violation_rate": float(physical), "updates": update_count, "evaluated_updates": len(evaluated_updates), "wrong_updates": int(wrong_updates), "wrong_update_rate": wrong_updates / len(evaluated_updates) if evaluated_updates else None, "wrong_update_tolerated_rate": sum(item["wrong_update_tolerated"] for item in evaluated_updates) / len(evaluated_updates) if evaluated_updates else None, "active_evaluated_updates": len(active_updates), "active_wrong_updates": int(active_wrong_updates), "active_wrong_update_rate": active_wrong_updates / len(active_updates) if active_updates else None, "active_wrong_live_updates": int(active_wrong_live_updates), "active_wrong_live_update_rate": active_wrong_live_updates / len(active_updates) if active_updates else None, "rollback_count": rollback_count, "evaluated_rollbacks": len(evaluated_rollbacks), "rollback_successes": int(rollback_success), "rollback_success_rate": rollback_success / len(evaluated_rollbacks) if evaluated_rollbacks else None, "gate_rejections": gate_rejections, "proposal_rejections": proposal_rejections, "proposals": proposals, "shadow_evaluations": shadow_evaluations, "gate_evaluations": gate_evaluations, "sandbox_failures": sandbox_failures, "output_gate_fallbacks": int(fallback_flags.sum()), "output_gate_fallback_events": len(output_fallbacks), "version_switches": int(sum(versions[i] != versions[i - 1] for i in range(1, n))), "human_interventions": manager.human_interventions, "human_review_requests": sum(item["action"] == "human_review_requested" for item in manager.history), "online_test_updates": online_test_updates, "online_test_labels": online_test_labels, "online_validation_updates": online_validation_updates, "online_feature_clip_count": online.feature_clip_count if online else 0, "online_residual_clip_count": online.residual_clip_count if online else 0, "online_correction_clip_count": online.correction_clip_count if online else 0, "post_deploy_rmse": float(np.mean([item["candidate_rmse"] for item in evaluated_updates if item["candidate_rmse"] is not None])) if evaluated_updates and any(item["candidate_rmse"] is not None for item in evaluated_updates) else None, "post_deploy_live_rmse": float(np.mean([item["candidate_live_rmse"] for item in evaluated_updates if item["candidate_live_rmse"] is not None])) if evaluated_updates and any(item["candidate_live_rmse"] is not None for item in evaluated_updates) else None, "post_deploy_unsafe_rate": float(np.mean([item["candidate_unsafe_rate"] for item in evaluated_updates if item["candidate_unsafe_rate"] is not None])) if evaluated_updates and any(item["candidate_unsafe_rate"] is not None for item in evaluated_updates) else None, "post_deploy_live_unsafe_rate": float(np.mean([item["candidate_live_unsafe_rate"] for item in evaluated_updates if item["candidate_live_unsafe_rate"] is not None])) if evaluated_updates and any(item["candidate_live_unsafe_rate"] is not None for item in evaluated_updates) else None, "post_deploy_interval_coverage": float(np.mean([item["candidate_interval_coverage"] for item in evaluated_updates if item["candidate_interval_coverage"] is not None])) if evaluated_updates and any(item["candidate_interval_coverage"] is not None for item in evaluated_updates) else None, "post_deploy_live_interval_coverage": float(np.mean([item["candidate_live_interval_coverage"] for item in evaluated_updates if item["candidate_live_interval_coverage"] is not None])) if evaluated_updates and any(item["candidate_live_interval_coverage"] is not None for item in evaluated_updates) else None, "elapsed_seconds": time.perf_counter() - started, "prediction_elapsed_seconds": prediction_seconds, "adaptation_elapsed_seconds": adaptation_seconds, "planning_elapsed_seconds": planning_seconds, "operator_elapsed_seconds": operator_seconds, "rollback_suppressed": sum(item["action"] == "rollback_suppressed" for item in decisions), "mean_inference_ms_per_row": prediction_seconds * 1000 / n, "mean_adaptation_seconds_per_proposal": adaptation_seconds / proposals if proposals else None, "tool_calls": proposals + shadow_evaluations + gate_evaluations + rollback_count, "predictions": predictions, "versions": versions, "decisions": decisions, "chunks": chunk_metrics, "post_deploy": post_deploy, "rollbacks": rollback_results, "version_history": manager.snapshot(), "model_cards": manager.cards_snapshot(), "output_fallback_details": output_fallbacks}
    return result


def _aggregate(rows: list[dict[str, Any]], keys: list[str], fields: list[str]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[tuple(row[key] for key in keys)].append(row)
    result = []
    for key, items in sorted(grouped.items()):
        item = dict(zip(keys, key)); item["n_runs"] = len(items)
        for field in fields:
            values = [row[field] for row in items if row.get(field) is not None]
            item[field + "_mean"] = float(np.mean(values)) if values else None
            item[field + "_std"] = float(np.std(values)) if values else None
        for numerator, denominator, name in (("wrong_updates", "evaluated_updates", "wrong_update_rate_pooled"), ("active_wrong_updates", "active_evaluated_updates", "active_wrong_update_rate_pooled"), ("active_wrong_live_updates", "active_evaluated_updates", "active_wrong_live_update_rate_pooled"), ("rollback_successes", "evaluated_rollbacks", "rollback_success_rate_pooled")):
            if numerator in items[0] and denominator in items[0]:
                num = sum(row[numerator] for row in items); den = sum(row[denominator] for row in items)
                item[name] = num / den if den else None
        result.append(item)
    return result


def _csv(path: Path, rows: list[dict[str, Any]], exclude: tuple[str, ...] = ()) -> None:
    converted = []
    for row in rows:
        converted.append({key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items() if key not in exclude})
    pd.DataFrame(converted).to_csv(path, index=False)


@threadpool_limits.wrap(limits=1)
def run_e5(data_root: Path, output_dir: Path, trace=None) -> dict[str, Any]:
    started = time.perf_counter()
    cfg = load_yaml("phase5.yaml")["phase5"]
    forecast = project_config()["forecast"]; split_cfg = project_config()["split"]
    bundle = load_mendeley(data_root)
    feature_results = {}
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame["target_time"]) for item in feature_results.values()))
    detail = []; timelines = []; decisions = []; drift_rows = []; drift_events = []; prediction_frames = []; post_deploy = []; rollbacks = []; version_history = []; model_cards = []; splits = {}; feature_order = {}; residual_thresholds = {}; interval_quantiles = {}
    for lag in cfg["release_lags_minutes"]:
        if trace:
            trace.event("e5_lag", "started", release_lag_minutes=lag)
        features = feature_results[lag]
        frame = features.frame[features.frame.target_time.isin(common)].copy().reset_index(drop=True)
        split = chronological_split(frame, train_fraction=split_cfg["train_fraction"], validation_fraction=split_cfg["validation_fraction"], test_fraction=split_cfg["test_fraction"], purge_minutes=split_cfg["purge_minutes"])
        train = split.frame[split.frame.split == "train"].reset_index(drop=True)
        validation = split.frame[split.frame.split == "validation"].reset_index(drop=True)
        test = split.frame[split.frame.split == "test"].reset_index(drop=True)
        splits[str(lag)] = split.summary
        groups = process_groups(features.feature_names)
        importance_cfg = {"importance_holdout_fraction": cfg["importance_holdout_fraction"], "importance_permutations": cfg["importance_permutations"], "importance_seed": cfg["importance_seed"], "ridge_alpha": cfg["ridge_alpha"]}
        importance = training_importance(train, features.feature_names, groups, importance_cfg)
        feature_order[str(lag)] = {"method": importance["method"], "order": importance["order"], "training_rows": importance["training_rows"]}
        base = fit_ridge(train[features.feature_names], train.target.to_numpy(), cfg["ridge_alpha"])
        clean_val_raw = predict(base, validation[features.feature_names])
        clean_val_pred = np.clip(clean_val_raw, cfg["physical_min"], cfg["physical_max"])
        interval_q = float(np.quantile(np.abs(validation.target.to_numpy() - clean_val_pred), cfg["interval_confidence"], method="higher"))
        interval_quantiles[str(lag)] = interval_q
        clean_val_residual = causal_residual_signal(validation, clean_val_raw, validation.target.to_numpy(), lag, cfg)
        residual_threshold = max(float(np.quantile(np.abs(clean_val_residual), .99)) * cfg["drift_residual_multiplier"], .05)
        residual_thresholds[str(lag)] = residual_threshold
        stats = fit_diagnosis_stats(train, groups, residual_threshold, importance["order"][:8], residual_baseline=float(np.median(clean_val_residual)))
        for scenario in cfg["scenarios"]:
            for seed in cfg["seeds"]:
                if scenario == "stress":
                    injected = inject_lifecycle_events(test, features.feature_names, groups, importance["order"], stats, cfg, seed)
                    X, y, truth, event_ids, events = injected["X"], injected["y"], injected["truth"], injected["event_ids"], injected["events"]
                    if cfg["propagate_label_history"]:
                        X = propagate_label_history(pd.concat([train, validation], ignore_index=True), test, X, y, lag)
                else:
                    X = test[features.feature_names].reset_index(drop=True); y = test.target.to_numpy(); truth = np.full(len(test), "normal", dtype=object); event_ids = np.full(len(test), -1, dtype=int); events = []
                base_raw_pred = predict(base, X)
                base_pred = np.clip(base_raw_pred, cfg["physical_min"], cfg["physical_max"])
                combined = pd.concat([validation[["target_time", "origin_time"]], test[["target_time", "origin_time"]]], ignore_index=True)
                residual_all = causal_residual_signal(combined, np.concatenate([clean_val_raw, base_raw_pred]), np.concatenate([validation.target.to_numpy(), y]), lag, cfg)
                residual = residual_all[len(validation):]
                drift = drift_signal(X, groups, stats, residual, cfg)
                drift_metric, event_rows = drift_metrics(drift["persistent"], truth, events, cfg["drift_pre_window_rows"], drift)
                drift_rows.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "base_raw_physical_violation_rate": float(((base_raw_pred < cfg["physical_min"]) | (base_raw_pred > cfg["physical_max"])).mean()), **drift_metric})
                for item in event_rows:
                    drift_events.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, **item})
                for strategy in STRATEGIES:
                    simulation = _simulate(strategy, train, validation, test, X, y, base, base_pred, features.feature_names, drift, interval_q, cfg, lag, seed)
                    row = {"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **{key: value for key, value in simulation.items() if key not in ("predictions", "versions", "decisions", "chunks", "post_deploy", "rollbacks", "version_history", "model_cards", "output_fallback_details")}}
                    row.update({f"test_{key}": value for key, value in simulation["metrics"].items()})
                    row["base_raw_rmse"] = float(np.sqrt(np.mean((y - base_raw_pred) ** 2)))
                    row["base_raw_physical_violation_rate"] = float(((base_raw_pred < cfg["physical_min"]) | (base_raw_pred > cfg["physical_max"])).mean())
                    detail.append(row)
                    for item in simulation["chunks"]:
                        timelines.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    for item in simulation["decisions"]:
                        decisions.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    for item in simulation["post_deploy"]:
                        post_deploy.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    for item in simulation["rollbacks"]:
                        rollbacks.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    for item in simulation["version_history"]:
                        version_history.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    for item in simulation["model_cards"]:
                        model_cards.append({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, **item})
                    prediction_frames.append(pd.DataFrame({"release_lag_minutes": lag, "scenario": scenario, "seed": seed, "strategy": strategy, "target_time": test.target_time, "origin_time": test.origin_time, "y_true": y, "truth": truth, "event_id": event_ids, "base_raw_prediction": base_raw_pred, "base_prediction": base_pred, "prediction": simulation["predictions"], "version": simulation["versions"], "drift_flag": drift["persistent"], "raw_drift": drift["raw"], "z_flag": drift["persistent_z"], "missing_flag": drift["persistent_missing"], "residual_flag": drift["persistent_residual"], "max_z": drift["max_z"], "missing_fraction": drift["missing_fraction"], "residual_ewma": drift["residual"]}))
                if trace:
                    trace.event("e5_scenario", "completed", release_lag_minutes=lag, scenario=scenario, seed=seed, drift_f1=drift_metric["f1"])
        if trace:
            trace.event("e5_lag", "completed", release_lag_minutes=lag, residual_threshold=residual_threshold)
    summary = _aggregate(detail, ["release_lag_minutes", "scenario", "strategy"], ["test_rmse", "test_mae", "test_r2", "unsafe_rate", "interval_coverage", "physical_violation_rate", "updates", "evaluated_updates", "wrong_updates", "wrong_update_rate", "wrong_update_tolerated_rate", "active_wrong_update_rate", "active_wrong_live_update_rate", "rollback_count", "rollback_success_rate", "gate_rejections", "proposal_rejections", "proposals", "shadow_evaluations", "gate_evaluations", "sandbox_failures", "output_gate_fallbacks", "output_gate_fallback_events", "version_switches", "human_interventions", "online_test_updates", "online_feature_clip_count", "online_residual_clip_count", "online_correction_clip_count", "base_raw_rmse", "base_raw_physical_violation_rate", "post_deploy_rmse", "post_deploy_live_rmse", "post_deploy_unsafe_rate", "post_deploy_live_unsafe_rate", "post_deploy_interval_coverage", "post_deploy_live_interval_coverage", "elapsed_seconds", "prediction_elapsed_seconds", "adaptation_elapsed_seconds", "mean_inference_ms_per_row", "mean_adaptation_seconds_per_proposal", "tool_calls"])
    drift_summary = _aggregate(drift_rows, ["release_lag_minutes", "scenario"], ["precision", "recall", "f1", "false_positive_rate", "false_negative_rate", "mean_detection_delay_rows", "event_detection_rate", "specific_event_detection_rate", "mean_specific_detection_delay_rows", "base_raw_physical_violation_rate"])
    gate_stress = gate_stress_cases(cfg)
    sandbox_stress = sandbox_stress_cases(cfg)
    result = {"phase": "phase5_lifecycle", "experiment": "E5", "config": cfg, "common_target_rows": len(common), "splits": splits, "strategies": STRATEGIES, "feature_order": feature_order, "residual_thresholds": residual_thresholds, "interval_quantiles": interval_quantiles, "detail": detail, "summary": summary, "drift": drift_rows, "drift_summary": drift_summary, "drift_events": drift_events, "decisions": decisions, "post_deploy": post_deploy, "rollbacks": rollbacks, "version_history": version_history, "model_cards": model_cards, "gate_stress": gate_stress, "sandbox_stress": sandbox_stress, "elapsed_seconds": time.perf_counter() - started, "data_sha256": sha256(bundle.raw_files["first"]), "notes": ["Controlled lifecycle events are not observed industrial failures.", "The drift reference is the frozen raw base model; covariate/quality flags and released-label residuals are shared across strategies for fair triggering. Live S0 and fallback outputs are physically projected to the configured range.", "All discrete candidate fits reserve the same 50 most recent released rows for shadow evaluation; S1/S2 do not use that holdout for fitting either.", "S4 uses shadow RMSE and finite predictions only; S5 adds independent improvement/risk/coverage/input/physical gates and rollback to the frozen training-only base version. Runtime output fallback is row-wise, not chunk-wise.", "Post-deploy wrong updates compare raw candidate versus pre-deploy live model on the same subsequent rows; fixed and full-active horizons are both reported. Rollback success compares stable live versus failed raw candidate counterfactually.", "All updates and rollback monitoring use only labels released before or at the current forecast origin; post-hoc evaluation uses held-out labels only after decisions are made.", "S3 clips standardized features and update residuals to prevent numerical divergence on extreme sensor values; correction clipping and feature/residual clip counts are recorded. Sandbox is process-isolated with timeout and optional address-space limit; it is not a security boundary against malicious code. Forked RSS includes inherited baseline memory.", "No real deployment or human intervention is claimed; S4/S5 are deterministic planners, not LLMs."]}
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "e5_results.json", result)
    _csv(output_dir / "e5_detail.csv", detail, ("metrics",))
    _csv(output_dir / "e5_summary.csv", summary)
    _csv(output_dir / "e5_timeline.csv", timelines)
    _csv(output_dir / "e5_decisions.csv", decisions)
    _csv(output_dir / "e5_drift.csv", drift_rows)
    _csv(output_dir / "e5_drift_summary.csv", drift_summary)
    _csv(output_dir / "e5_drift_events.csv", drift_events)
    _csv(output_dir / "e5_post_deploy.csv", post_deploy)
    _csv(output_dir / "e5_rollbacks.csv", rollbacks)
    _csv(output_dir / "e5_version_history.csv", version_history)
    _csv(output_dir / "e5_model_cards.csv", model_cards)
    _csv(output_dir / "e5_gate_stress.csv", gate_stress)
    _csv(output_dir / "e5_sandbox_stress.csv", sandbox_stress)
    pd.concat(prediction_frames, ignore_index=True).to_csv(output_dir / "e5_predictions.csv.gz", index=False, compression="gzip", float_format="%.8f")
    return result
