import hashlib
import time
from dataclasses import dataclass
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ..adaptation.missingness import Scenario as MissingScenario, apply_mask, generate_mask, mask_digest, process_groups
from ..adaptation.planner import ACTIONS, adaptive_actions, calibrate_policy, risk_scores, state_features
from ..adaptation.strategies import GroupImputers, SubsetBank, predict, training_importance
from ..config import load_yaml
from ..intelligence.diagnosis import causal_residual_signal, diagnose, fit_diagnosis_stats, input_signals
from ..intelligence.uncertainty import calibrate_uncertainty, ensemble_predictions, fit_expanding_ensemble, uncertainty_state
from ..lifecycle.admission import AdmissionEvidence, AdmissionGate
from ..lifecycle.events import drift_signal
from ..lifecycle.runtime import measure_inference
from ..lifecycle.strategies import fit_candidate, input_quality, model_fingerprint, release_ends, safe_array, shadow_metrics
from ..transfer.strategies import agent_selection, fit_fine_tune, fit_scratch, fit_source, make_context, predict_strategy
from .contracts import DomainContract, Scenario
from .real_data import RealData, released_before
from .roles import model_manifest
from .tools import ToolFailure


@dataclass
class StrategyModel:
    strategy: str
    context: Any
    fitted: dict[str, Any]

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return predict_strategy(self.strategy, self.context, X, self.fitted)

    def fingerprint(self) -> str:
        payload = {"strategy": self.strategy, "source": self.context.source_model, "target_preprocessor": self.context.target_preprocessor, "coral": self.context.coral_matrix, "fitted": self.fitted}
        return hashlib.sha256(joblib.hash(payload, hash_name="sha1").encode()).hexdigest()[:16]


def _mask(X: pd.DataFrame, groups: list[str]) -> np.ndarray:
    return np.column_stack([~np.isfinite(X[f"latest__{group}"].to_numpy(dtype=float)) | ~np.isfinite(X[f"mean6h__{group}"].to_numpy(dtype=float)) for group in groups]) if groups else np.zeros((len(X), 0), dtype=bool)


def _counts(values: np.ndarray) -> dict[str, int]:
    keys, counts = np.unique(np.asarray(values, dtype=str), return_counts=True)
    return {str(key): int(value) for key, value in zip(keys, counts)}


def _rmse(y: np.ndarray, pred: np.ndarray) -> float | None:
    y = np.asarray(y, dtype=float); pred = np.asarray(pred, dtype=float)
    take = np.isfinite(y) & np.isfinite(pred)
    return float(np.sqrt(np.mean((y[take] - pred[take]) ** 2))) if take.any() else None


class RealResources:
    """Shared E2–E4 setup: train-only fits, clean validation calibration, no shadow/test labels."""

    def __init__(self, train: pd.DataFrame, clean_validation: pd.DataFrame, feature_names: list[str], lag: int, e2: dict[str, Any], e3: dict[str, Any], e4: dict[str, Any], calibration_specs: list[dict[str, Any]]):
        started = time.perf_counter()
        self.feature_names = list(feature_names); self.groups = process_groups(feature_names); self.lag = lag
        self.base = fit_source(train[feature_names], train.target.to_numpy(), e2["source_ridge_alpha"])
        self.importance = training_importance(train, feature_names, self.groups, e3)
        self.critical = self.importance["order"][:e3["critical_group_count"]]
        self.bank = SubsetBank(train, clean_validation, feature_names, self.groups, self.importance, e3)
        self.imputers = GroupImputers(train, feature_names, self.groups, e3)
        clean_pred = self.base.predict(clean_validation[feature_names])
        self.clean_rmse = _rmse(clean_validation.target.to_numpy(), clean_pred)
        clean_residual = causal_residual_signal(clean_validation, clean_pred, clean_validation.target.to_numpy(), lag, e4)
        threshold = max(float(np.quantile(np.abs(clean_residual), .99)) * e4["diagnosis_residual_threshold_multiplier"], 0.05)
        self.stats = fit_diagnosis_stats(train, self.groups, threshold, self.importance["order"][:e4["feature_top_k"]], residual_baseline=float(np.median(clean_residual)))
        signals = self.diagnostic_signals(clean_validation[feature_names], e4)
        ensemble = fit_expanding_ensemble(train, feature_names, e4)
        ensemble_mean, ensemble_std = ensemble_predictions(ensemble, clean_validation[feature_names])
        self.uncertainty = calibrate_uncertainty([{"scenario": "clean", "split": "validation", "y": clean_validation.target.to_numpy(), "base_pred": clean_pred, "ensemble_mean": ensemble_mean, "ensemble_std": ensemble_std, "state": uncertainty_state(clean_validation[feature_names], signals["max_z"], max(float(train.target.std()), 1e-9))}], e4)
        self.calibration_scenarios = []
        records = []
        for spec in calibration_specs:
            scenario = MissingScenario(spec["mechanism"], float(spec["ratio"]), int(spec.get("seed", 42)), variant=spec.get("variant"), window_hours=spec.get("window_hours"), tier=spec.get("tier"))
            mask = generate_mask(clean_validation.target_time, self.groups, scenario, e3, self.importance["order"], 1)
            X = apply_mask(clean_validation, feature_names, self.groups, mask)
            candidates = self.candidates(X, mask, scenario.seed)
            records.append({"mask": mask, "y": clean_validation.target.to_numpy(), "predictions": candidates["predictions"]})
            self.calibration_scenarios.append({**scenario.to_dict(), "mask_sha256": mask_digest(mask), "rows": len(mask)})
        if not records:
            raise ValueError("Real E3 calibration requires at least one validation-only missingness scenario")
        self.e3_policy = calibrate_policy(records, self.groups, self.critical, self.clean_rmse, e3)
        self.setup_seconds = time.perf_counter() - started

    def diagnostic_signals(self, X: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, np.ndarray]:
        X = X.copy().reset_index(drop=True)
        mask = _mask(X, self.groups)
        for gi, group in enumerate(self.groups):
            for prefix in ("latest__", "mean6h__"):
                column = prefix + group
                X.loc[mask[:, gi], column] = self.stats.means[group]
        signals = input_signals(X, self.groups, self.stats, cfg)
        signals["stuck"] = signals["stuck"] & ~mask.any(axis=1)
        return signals

    def candidates(self, X: pd.DataFrame, mask: np.ndarray, seed: int, call=None) -> dict[str, Any]:
        X = X.reset_index(drop=True)
        invoke = (lambda operator, fn: call(operator, fn)) if call else (lambda operator, fn: fn())
        median = self.base.predict(X)
        knn_X = invoke("op.knn_imputation", lambda: self.imputers.transform("knn", X, seed)) if mask.any() else X.copy()
        mice_X = invoke("op.mice_imputation", lambda: self.imputers.transform("mice", X, seed)) if mask.any() else X.copy()
        subset, subset_models = invoke("op.dynamic_feature_subset", lambda: self.bank.predict(X, mask))
        label = self.bank.label_predict(X)
        return {"predictions": {"median": median, "knn": self.base.predict(knn_X), "mice": self.base.predict(mice_X), "subset": subset, "label_history": label}, "knn_X": knn_X, "mice_X": mice_X, "subset_models": subset_models}

    def summary(self) -> dict[str, Any]:
        return {"release_lag_minutes": self.lag, "training_importance": {"method": self.importance["method"], "order": self.importance["order"], "training_rows": self.importance["training_rows"]}, "critical_groups": self.critical, "e3_calibration": {"method": self.e3_policy["method"], "global_action": self.e3_policy["global_action"], "state_policy": self.e3_policy["state_policy"], "validation_rows": self.e3_policy["validation_rows"], "rejection_threshold": self.e3_policy["rejection_threshold"], "scenarios": self.calibration_scenarios}, "e4": {"residual_threshold": self.stats.residual_threshold, "residual_baseline": self.stats.residual_baseline, "monitored_groups": self.stats.monitored_groups, "uncertainty_global_q": self.uncertainty["global_q"], "uncertainty_state_q": self.uncertainty["state_q"]}, "setup_seconds": self.setup_seconds}


class RealTools:
    """Unified real-data ToolProvider: E2 transfer, E3 adaptation, E4 diagnosis, E5 lifecycle."""

    def __init__(self, domain: DomainContract, scenario: Scenario, data: RealData, policy: dict[str, Any], resources: RealResources | None = None, configs: dict[str, Any] | None = None, seed: int = 42):
        self.domain = domain; self.scenario = scenario; self.data = data; self.policy = policy; self.seed = seed
        self.calls: list[dict[str, Any]] = []; self.transfer_info = {}; self.candidate = None; self._plans = {}
        self.transfer_policy = None; self.capability_enabled = True; self.feature_knowledge = True; self.adaptation_mode = None; self.conservative_missing = False; self._agentic_policy = None; self.runtime_policy = None
        self.e2 = (configs or {}).get("e2", load_yaml("phase2.yaml")["phase2"])
        self.e3 = (configs or {}).get("e3", load_yaml("phase3.yaml")["phase3"])
        self.e4 = (configs or {}).get("e4", load_yaml("phase4.yaml")["phase4"])
        self.e5 = (configs or {}).get("e5", load_yaml("phase5.yaml")["phase5"])
        self.real_cfg = (configs or {}).get("real", {})
        if resources is None:
            resources = RealResources(data.frames["train"], data.frames["validation"], data.feature_names, data.release_lag_minutes, self.e2, self.e3, self.e4, self.real_cfg.get("calibration_scenarios", []))
        self.resources = resources; self.stable = resources.base
        boundary = data.frames["shadow"].origin_time.iloc[0] if len(data.frames["shadow"]) else data.frames["test"].origin_time.iloc[0]
        self.validation_released = released_before(data.frames["validation"], boundary, data.release_lag_minutes)
        self.target_budget = int(self.validation_released.sum())
        self.fit_frame = data.frames["validation"].iloc[self.validation_released].reset_index(drop=True)

    def _call(self, operator: str, fn):
        start = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:
            self.calls.append({"operator": operator, "success": False, "elapsed_seconds": time.perf_counter() - start, "error": f"{type(exc).__name__}: {exc}"})
            raise
        self.calls.append({"operator": operator, "success": True, "elapsed_seconds": time.perf_counter() - start})
        return value

    def _raw(self, model, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float).reshape(-1)

    def _e3_policy(self) -> dict[str, Any]:
        if not self.conservative_missing:
            return self.resources.e3_policy
        if self._agentic_policy is None:
            from ..agentic.policies import conservative_e3_policy
            cfg = load_yaml("agentic.yaml")["agentic"]["missing"]
            self._agentic_policy = conservative_e3_policy(self.resources.e3_policy, float(cfg["minimum_improvement"]), int(cfg["minimum_state_rows"]))
        return self._agentic_policy

    def _e3_plan(self, X: pd.DataFrame) -> dict[str, Any]:
        X = X.reset_index(drop=True)
        policy = self._e3_policy()
        key = hashlib.sha256(pd.util.hash_pandas_object(X, index=False).values.tobytes() + f"{self.conservative_missing}:{self.feature_knowledge}:{self.adaptation_mode}".encode()).hexdigest()
        if key in self._plans:
            return self._plans[key]
        mask = _mask(X, self.resources.groups)
        if not mask.any():
            plan = {"mask": mask, "actions": np.full(len(X), "none", dtype=object), "risk": np.zeros(len(X)), "accepted": np.ones(len(X), dtype=bool), "candidates": None, "mask_sha256": mask_digest(mask)}
            self._plans[key] = plan
            return plan
        candidates = self.resources.candidates(X, mask, self.seed, self._call)
        if self.adaptation_mode in ("median", "knn"):
            state = state_features(mask, self.resources.groups, self.resources.critical if self.feature_knowledge else [])
            actions = np.where(mask.any(axis=1), self.adaptation_mode, "none")
        else:
            actions, state = self._call("op.dynamic_feature_subset", lambda: adaptive_actions(mask, self.resources.groups, self.resources.critical if self.feature_knowledge else [], policy))
            if self.adaptation_mode == "global":
                actions = np.where(mask.any(axis=1), policy["global_action"], "none")
        risk = self._call("op.risk_rejection", lambda: risk_scores(candidates["predictions"], state, self.resources.clean_rmse, self.e3))
        actions = actions.copy(); actions[~mask.any(axis=1)] = "none"
        accepted = risk <= policy["rejection_threshold"]
        plan = {"mask": mask, "actions": actions, "risk": risk, "accepted": accepted, "candidates": candidates, "mask_sha256": mask_digest(mask)}
        self._plans[key] = plan
        return plan

    def diagnose(self) -> dict[str, Any]:
        train = self.data.frames["train"]; validation = self.data.frames["validation"]
        combined = pd.concat([train, validation], ignore_index=True)
        predictions = self._raw(self.stable, combined[self.data.feature_names])
        residual = self._call("op.residual_monitor", lambda: causal_residual_signal(combined, predictions, combined.target.to_numpy(), self.data.release_lag_minutes, self.e4)[len(train):])
        signals = self._call("op.zscore_anomaly", lambda: self.resources.diagnostic_signals(validation[self.data.feature_names], self.e4))
        d3, evidence = diagnose(signals, residual, self.resources.stats, self.e4, "D3_agent_verified")
        e5_signal = self._call("op.drift_detection", lambda: drift_signal(validation[self.data.feature_names], self.resources.groups, self.resources.stats, residual, self.e5))
        shadow_X = self.data.shadow_X
        shadow_signals = self.resources.diagnostic_signals(shadow_X, self.e4)
        shadow_d3, _ = diagnose(shadow_signals, np.zeros(len(shadow_X)), self.resources.stats, self.e4, "D3_agent_verified")
        shadow_drift = drift_signal(shadow_X, self.resources.groups, self.resources.stats, np.zeros(len(shadow_X)), self.e5)
        validation_counts = _counts(d3); shadow_counts = _counts(shadow_d3)
        validation_trigger = sum(validation_counts.get(key, 0) for key in ("target_shift", "covariate_shift")) / max(len(validation), 1)
        shadow_missing = float(shadow_drift["persistent_missing"].mean()) if len(shadow_X) else 0.0
        validation_residual_persistent = float(e5_signal["persistent_residual"].mean())
        trigger_fraction = float(self.real_cfg.get("diagnosis_trigger_fraction", 0.02))
        reasons = []
        if validation_trigger >= trigger_fraction: reasons.append("validation_d3_target_or_covariate_shift")
        if validation_residual_persistent >= trigger_fraction: reasons.append("validation_released_residual_persistent")
        if shadow_missing >= self.e5["drift_chunk_fraction"]: reasons.append("shadow_feature_only_persistent_missing")
        return {"method": "E4_D3_agent_verified+E5_drift_signal", "drift": bool(reasons), "trigger_reasons": reasons, "validation_rows": len(validation), "validation_d3_counts": validation_counts, "validation_d3_evidence_counts": _counts(evidence), "validation_trigger_fraction": validation_trigger, "validation_persistent_drift_fraction": float(e5_signal["persistent"].mean()), "validation_persistent_residual_fraction": validation_residual_persistent, "validation_persistent_z_fraction": float(e5_signal["persistent_z"].mean()), "validation_residual_mean": float(np.mean(residual)), "validation_residual_rmse": float(np.sqrt(np.mean(residual ** 2))), "shadow_feature_only_d3_counts": shadow_counts, "shadow_missing_fraction": float(shadow_drift["missing_fraction"].mean()) if len(shadow_X) else 0.0, "shadow_persistent_missing_fraction": shadow_missing, "residual_threshold": self.resources.stats.residual_threshold, "residual_baseline": self.resources.stats.residual_baseline, "uncertainty_global_q": self.resources.uncertainty["global_q"], "uncertainty_state_q": self.resources.uncertainty["state_q"], "label_release_lag_minutes": self.data.release_lag_minutes, "shadow_labels_used": False, "tool_calls": ["op.residual_monitor", "op.zscore_anomaly", "op.stuck_sensor_detection", "op.drift_detection"]}

    def adapt(self) -> dict[str, Any]:
        X = self.data.shadow_X; plan = self._e3_plan(X); mask = plan["mask"]; policy = self._e3_policy()
        missing = {group: float(mask[:, gi].mean()) for gi, group in enumerate(self.resources.groups) if mask[:, gi].any()}
        protected_missing = all(name in X and bool(X[name].isna().all()) for name in ("last_si", "si_mean_3"))
        if mask.size and mask.all() and protected_missing:
            return {"action": "abstain", "evidence": {"method": "E3_grouped_planner", "critical_missing": list(self.resources.groups), "missing_fraction_by_group": missing, "substitute_verified": False}, "tool_calls": ["op.risk_rejection"]}
        action = "e3_adaptive_planner" if mask.any() else "none"
        evidence = {"method": "E3_grouped_planner", "missing_fraction": float(mask.mean()) if mask.size else 0.0, "missing_fraction_by_group": missing, "critical_groups": self.resources.critical if self.feature_knowledge else [], "feature_knowledge": self.feature_knowledge, "adaptation_mode": self.adaptation_mode or "risk_aware", "global_action": policy["global_action"], "state_policy": policy["state_policy"], "calibration_method": policy["method"], "calibration_scenarios": len(self.resources.calibration_scenarios), "action_counts": _counts(plan["actions"]), "risk_rejected_rows": int((~plan["accepted"]).sum()), "risk_threshold": policy["rejection_threshold"], "shadow_rows": len(X)}
        return {"action": action, "evidence": evidence, "tool_calls": ["op.dynamic_feature_subset", "op.risk_rejection"] + (["op.knn_imputation", "op.mice_imputation"] if mask.any() else [])}

    def fit_candidate(self):
        def run():
            if self.scenario.tool_failure == "fit_candidate":
                raise ToolFailure("injected_candidate_fit_failure")
            frame = self.fit_frame
            if not len(frame):
                raise ToolFailure("no_released_validation_labels")
            X = frame[self.data.feature_names]; y = frame.target.to_numpy(dtype=float)
            context = make_context(self.data.train_X, self.data.train_y, self.data.validation_X, self.e2["source_ridge_alpha"], self.e2["coral_regularization"])
            manifest = model_manifest(self.domain)
            if not self.capability_enabled:
                manifest = {**manifest, "model_type": "unknown", "transfer_capability": "not_evaluated"}
            transfer_tools = self.e2["transfer_tools"] if self.capability_enabled else []
            if self.transfer_policy == "conservative_validation":
                from ..agentic.policies import conservative_transfer
                agentic_cfg = load_yaml("agentic.yaml")["agentic"]["transfer"]
                selected, plan, selection_evidence = self._call("op.capability_agent_transfer_selection", lambda: conservative_transfer(context, X, y, len(y), self.e2, manifest, transfer_tools, float(self.real_cfg.get("agentic_transfer_margin", agentic_cfg["minimum_improvement"])), int(self.real_cfg.get("agentic_transfer_blocks", agentic_cfg["chronological_blocks"])), int(self.real_cfg.get("agentic_transfer_min_block_wins", agentic_cfg["minimum_block_wins"])), int(self.real_cfg.get("agentic_transfer_minimum_target_labels", agentic_cfg["minimum_target_labels"]))))
            else:
                selected, plan = self._call("op.capability_agent_transfer_selection", lambda: agent_selection(context, X, y, len(y), self.e2["shift_threshold"], self.e2["min_internal_selection_labels"], self.e2["internal_train_fraction"], self.e2["scratch_ridge_alpha"], self.e2["residual_ridge_alpha"], manifest, transfer_tools))
                selection_evidence = {}
            split = int(len(y) * self.e2["internal_train_fraction"])
            e2_rmse = None; e5_rmse = None; e5_internal = None
            if split >= 3 and len(y) - split >= 2:
                train_X, val_X = X.iloc[:split], X.iloc[split:]
                train_y, val_y = y[:split], y[split:]
                fitted = {"T0_from_scratch": fit_scratch(context, train_X, train_y, self.e2["scratch_ridge_alpha"]) if selected == "T0_from_scratch" else None, "T2_fine_tune": fit_fine_tune(context, train_X, train_y, self.e2["residual_ridge_alpha"]) if selected == "T2_fine_tune" else None}
                e2_rmse = _rmse(val_y, predict_strategy(selected, context, val_X, fitted))
                history = pd.concat([self.data.frames["train"], frame.iloc[:split]], ignore_index=True).iloc[-self.e5["history_window_rows"]:].reset_index(drop=True)
                if len(history) >= self.e5["min_fit_rows"]:
                    e5_internal = self._call("op.lifecycle_planning", lambda: fit_candidate(history, self.data.feature_names, self.e5["ridge_alpha"]))
                    e5_rmse = _rmse(val_y, predict(e5_internal, val_X))
            e5_better = e5_rmse is not None and e2_rmse is not None and e5_rmse < e2_rmse * (1 - float(self.real_cfg.get("e5_selection_min_improvement", 0.02)))
            e5_block_wins = None
            if self.transfer_policy == "conservative_validation" and e5_internal is not None and e2_rmse is not None:
                e5_pred = predict(e5_internal, val_X)
                e2_pred = predict_strategy(selected, context, val_X, fitted)
                wins = 0
                for indices in np.array_split(np.arange(len(val_y)), int(self.real_cfg.get("agentic_transfer_blocks", 3))):
                    if len(indices) and _rmse(val_y[indices], e5_pred[indices]) < _rmse(val_y[indices], e2_pred[indices]): wins += 1
                e5_block_wins = wins
                e5_better = e5_better and wins >= int(self.real_cfg.get("agentic_transfer_min_block_wins", 2))
            e5_fallback = selected == "T1_direct" and e5_internal is not None and bool(self.real_cfg.get("e5_refit_if_direct", True)) and self.transfer_policy != "conservative_validation"
            choose_e5 = e5_better or e5_fallback
            final_strategy = "E5_refit" if choose_e5 else selected
            if choose_e5:
                history = pd.concat([self.data.frames["train"], frame], ignore_index=True).iloc[-self.e5["history_window_rows"]:].reset_index(drop=True)
                self.candidate = self._call("op.lifecycle_planning", lambda: fit_candidate(history, self.data.feature_names, self.e5["ridge_alpha"]))
            else:
                fitted = {"T0_from_scratch": fit_scratch(context, X, y, self.e2["scratch_ridge_alpha"]) if selected == "T0_from_scratch" else None, "T2_fine_tune": self._call("op.parameter_residual_ridge", lambda: fit_fine_tune(context, X, y, self.e2["residual_ridge_alpha"])) if selected == "T2_fine_tune" else None}
                self.candidate = StrategyModel(selected, context, fitted)
            operators = ["op.capability_agent_transfer_selection"]
            if e5_internal is not None: operators.append("op.lifecycle_planning")
            if selected == "T2_fine_tune": operators.append("op.parameter_residual_ridge")
            if selected == "T3_feature_alignment": operators.append("op.feature_standardization_alignment")
            if selected == "T4_coral": operators.append("op.coral_covariance_alignment")
            self.transfer_info = {"e2_selected_strategy": selected, "e2_plan": plan, "e2_internal_rmse": e2_rmse, "e5_internal_rmse": e5_rmse, "e5_block_wins": e5_block_wins, "selection_evidence": selection_evidence, "transfer_policy": self.transfer_policy, "selected_candidate": final_strategy, "selection_split": "validation_internal_chronological_holdout", "fit_split": "validation_released_before_shadow_origin", "target_budget": len(y), "shift": context.shift, "e5_history_rows": min(len(frame) + len(self.data.frames["train"]), self.e5["history_window_rows"]), "e5_final_fit": choose_e5, "selection_reason": "e5_internal_improvement" if e5_better else ("e2_direct_identical_to_stable_e5_refit_proposed_for_gate" if e5_fallback else "e2_capability_selection"), "tool_calls": list(dict.fromkeys(operators))}
            return self.candidate
        try:
            return self._call("op.lifecycle_planning", run)
        except ToolFailure:
            raise
        except Exception as exc:
            raise ToolFailure(f"real_candidate_fit_failed: {type(exc).__name__}: {exc}") from exc

    def shadow(self) -> dict[str, Any]:
        def run():
            if self.candidate is None:
                raise ToolFailure("candidate_not_fitted")
            X = self.data.shadow_X; frame = self.data.frames["shadow"]
            boundary = self.data.frames["test"].origin_time.iloc[0]
            released = released_before(frame, boundary, self.data.release_lag_minutes)
            plan = self._e3_plan(X)
            stable = self.predict(self.stable, X); candidate = self.predict(self.candidate, X)
            runtime = None
            if self.runtime_policy and self.runtime_policy.get("enabled", False):
                runtime = measure_inference(lambda: self._predict(self.candidate, X), len(X), int(self.runtime_policy.get("warmup_repeats", 1)), int(self.runtime_policy.get("measurement_repeats", 3)))
            y = self.data.shadow_y
            eligible = released & plan["accepted"] if y is not None else np.zeros(len(X), dtype=bool)
            metrics = shadow_metrics(y[eligible], stable[eligible], candidate[eligible], self.resources.uncertainty["global_q"], self.policy) if y is not None else {"rows": 0, "current_rmse": None, "candidate_rmse": None, "current_unsafe_rate": None, "candidate_unsafe_rate": None, "candidate_interval_coverage": None}
            quality = input_quality(X.iloc[released], self.data.feature_names, self.policy) if released.any() else {"input_missing_fraction": 0.0, "input_physical_violations": 0}
            widths = self.uncertainty_widths(X.iloc[eligible]) if eligible.any() else np.array([])
            state_coverage = float((np.abs(y[eligible] - candidate[eligible]) <= widths).mean()) if y is not None and eligible.any() else None
            return {**metrics, "labels_available": bool(y is not None and eligible.any()), "requested_rows": len(X), "released_rows": int(released.sum()), "e3_rejected_rows": int((released & ~plan["accepted"]).sum()), "candidate_predictions": candidate[eligible], "candidate_interval_state_coverage": state_coverage, "interval_q": self.resources.uncertainty["global_q"], "input_missing_fraction": quality["input_missing_fraction"], "input_physical_violations": quality["input_physical_violations"], "fit_rows": len(self.fit_frame), "fit_start": str(self.fit_frame.target_time.min()) if len(self.fit_frame) else None, "fit_end": str(self.fit_frame.target_time.max()) if len(self.fit_frame) else None, "release_boundary": str(boundary), "release_lag_minutes": self.data.release_lag_minutes, "runtime": runtime}
        return self._call("op.shadow_evaluation", run)

    def gate(self, evidence: dict[str, Any]):
        cfg = {**self.policy, "physical_min": self.domain.physical_bounds[0], "physical_max": self.domain.physical_bounds[1]}
        if self.runtime_policy and self.runtime_policy.get("enabled", False):
            cfg.update({key: value for key, value in self.runtime_policy.items() if key.startswith("max_")})
            cfg["require_runtime_evidence"] = True
        def run():
            return AdmissionGate(cfg).decide(AdmissionEvidence(evidence["rows"], evidence["current_rmse"], evidence["candidate_rmse"], evidence["current_unsafe_rate"], evidence["candidate_unsafe_rate"], evidence["candidate_interval_coverage"], evidence["candidate_predictions"], evidence["input_missing_fraction"], evidence["input_physical_violations"], evidence.get("runtime")))
        return self._call("op.candidate_admission", run)

    def monitor(self) -> dict[str, Any]:
        def run():
            if self.candidate is None:
                raise ToolFailure("candidate_not_fitted")
            frame = self.data.frames["test"]; X = self.data.test_X; y = self.data.test_y
            stable = self.predict(self.stable, X); raw = self.predict(self.candidate, X)
            plan = self._e3_plan(X)
            safe, reasons, invalid = safe_array(raw, stable, self.policy)
            fallback = invalid & np.isfinite(stable)
            predictions = safe.copy(); versions = np.full(len(X), "v1_candidate", dtype=object)
            ends = release_ends(frame, self.data.release_lag_minutes)
            chunk = int(self.e5["chunk_rows"]); window = int(self.e5["monitor_window_chunks"] * chunk)
            bad = 0; good = 0; rollback = False; degradation_detected = False; rollback_chunk = None; windows = []; evaluated = set()
            for chunk_index, start in enumerate(range(0, len(X), chunk)):
                if start == 0: continue
                released_end = min(start, int(ends[start])); indices = np.arange(max(0, released_end - window), released_end)
                if not len(indices): continue
                valid = np.isfinite(stable[indices]) & np.isfinite(predictions[indices])
                take = indices[valid]
                if len(take) < self.e5["monitor_min_rows"]:
                    windows.append({"chunk": chunk_index, "origin": str(frame.origin_time.iloc[start]), "released_end": released_end, "valid_rows": int(len(take)), "sufficient": False})
                    continue
                evaluated.update(take.tolist())
                active_rmse = _rmse(y[take], predictions[take]); stable_rmse = _rmse(y[take], stable[take])
                fallback_fraction = float(fallback[indices].mean())
                degraded = bool(active_rmse > stable_rmse * (1 + self.e5["rollback_degradation"]) or fallback_fraction > self.e5["rollback_output_fallback_fraction"])
                bad = bad + 1 if degraded else 0; good = good + 1 if not degraded else 0
                item = {"chunk": chunk_index, "origin": str(frame.origin_time.iloc[start]), "released_end": released_end, "window_start": int(indices[0]), "rows": int(len(take)), "sufficient": True, "active_rmse": active_rmse, "stable_rmse": stable_rmse, "fallback_fraction": fallback_fraction, "degraded": degraded, "bad_windows": bad, "good_windows": good}
                windows.append(item)
                if bad >= self.e5["rollback_persistence_chunks"]:
                    degradation_detected = True
                    if self.e5.get("rollback_enabled", True):
                        rollback = True; rollback_chunk = chunk_index
                        predictions[start:] = stable[start:]; versions[start:] = "v0_base"
                        item["action"] = "rollback"
                    else:
                        item["action"] = "rollback_suppressed"
                    break
            active_end = rollback_chunk * chunk if rollback_chunk is not None else len(X)
            return {"rows": len(X), "evaluated_rows": len(evaluated), "degraded": degradation_detected, "rollback": rollback, "rollback_suppressed": degradation_detected and not rollback, "rollback_chunk": rollback_chunk, "rollback_origin": str(frame.origin_time.iloc[rollback_chunk * chunk]) if rollback_chunk is not None else None, "windows": windows, "output_fallback_rows": int(fallback[:active_end].sum()), "candidate_invalid_rows_counterfactual": int(fallback.sum()), "e3_rejected_rows": int((~plan["accepted"]).sum()), "predictions": predictions, "stable_predictions": stable, "versions": versions, "release_lag_minutes": self.data.release_lag_minutes, "decision_label_policy": "only labels released at or before each chunk forecast origin; no future test labels"}
        return self._call("op.rollback_monitor", run)

    def _predict(self, model, X: pd.DataFrame) -> np.ndarray:
        frame = X.reset_index(drop=True); plan = self._e3_plan(frame)
        if not plan["mask"].any():
            output = self._raw(model, frame)
        else:
            output = np.full(len(frame), np.nan); actions = plan["actions"]; candidates = plan["candidates"]
            for action in [*ACTIONS, "none"]:
                take = actions == action
                if not take.any(): continue
                if action == "none": output[take] = self._raw(model, frame.iloc[take])
                elif action == "median": output[take] = self._raw(model, frame.iloc[take])
                elif action == "knn": output[take] = self._raw(model, candidates["knn_X"].iloc[take])
                elif action == "mice": output[take] = self._raw(model, candidates["mice_X"].iloc[take])
                elif action in ("subset", "label_history"): output[take] = candidates["predictions"][action][take]
            output[~plan["accepted"]] = np.nan
        if model is self.stable:
            finite = np.isfinite(output); output[finite] = np.clip(output[finite], *self.domain.physical_bounds)
        return output

    def predict(self, model, X: pd.DataFrame) -> np.ndarray:
        return self._call("op.output_validation", lambda: self._predict(model, X))

    def uncertainty_widths(self, X: pd.DataFrame) -> np.ndarray:
        signals = self.resources.diagnostic_signals(X, self.e4)
        state = uncertainty_state(X, signals["max_z"], max(float(self.data.frames["train"].target.std()), 1e-9))
        return np.array([self.resources.uncertainty["state_q"].get(str(key), self.resources.uncertainty["global_q"]) for key in state])

    def test_evidence(self) -> dict[str, Any]:
        plan = self._e3_plan(self.data.test_X)
        return {"actions": plan["actions"], "risk": plan["risk"], "accepted": plan["accepted"], "mask_sha256": plan["mask_sha256"], "action_counts": _counts(plan["actions"])}
