from dataclasses import dataclass
from typing import Any

import numpy as np

from ..contracts import GateDecision


@dataclass
class AdmissionEvidence:
    shadow_rows: int
    current_rmse: float | None
    candidate_rmse: float | None
    current_unsafe_rate: float | None
    candidate_unsafe_rate: float | None
    candidate_interval_coverage: float | None
    candidate_predictions: np.ndarray
    input_missing_fraction: float = 0.0
    input_physical_violations: int = 0
    runtime: dict[str, Any] | None = None


class AdmissionGate:
    """Independent deterministic admission gate; never delegates approval to an LLM."""

    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg

    def decide(self, evidence: AdmissionEvidence) -> GateDecision:
        reasons = []
        if evidence.shadow_rows < self.cfg["min_shadow_rows"]:
            reasons.append("insufficient_shadow_evidence")
        pred = np.asarray(evidence.candidate_predictions).reshape(-1)
        if len(pred) != evidence.shadow_rows:
            reasons.append("wrong_prediction_shape")
        if not len(pred) or not np.isfinite(pred).all():
            reasons.append("nonfinite_or_empty_prediction")
        if np.isfinite(pred).any() and ((pred < self.cfg["physical_min"]) | (pred > self.cfg["physical_max"])).any():
            reasons.append("physical_range_violation")
        if evidence.current_rmse is None or evidence.candidate_rmse is None or not np.isfinite(evidence.current_rmse) or not np.isfinite(evidence.candidate_rmse):
            reasons.append("invalid_rmse")
        elif evidence.candidate_rmse > evidence.current_rmse * (1 - self.cfg["min_improvement"]):
            reasons.append("insufficient_improvement")
        if evidence.current_unsafe_rate is None or evidence.candidate_unsafe_rate is None or not np.isfinite(evidence.current_unsafe_rate) or not np.isfinite(evidence.candidate_unsafe_rate):
            reasons.append("invalid_risk_evidence")
        elif evidence.candidate_unsafe_rate > evidence.current_unsafe_rate + self.cfg["max_risk_increase"]:
            reasons.append("risk_increase")
        elif evidence.candidate_unsafe_rate > self.cfg["max_unsafe_rate"]:
            reasons.append("absolute_risk_exceeded")
        if self.cfg.get("require_interval_coverage", True):
            if evidence.candidate_interval_coverage is None or not np.isfinite(evidence.candidate_interval_coverage):
                reasons.append("invalid_interval_coverage")
            elif evidence.candidate_interval_coverage < self.cfg["min_interval_coverage"]:
                reasons.append("interval_coverage_below_minimum")
        if not np.isfinite(evidence.input_missing_fraction) or evidence.input_missing_fraction > self.cfg["max_input_missing_fraction"]:
            reasons.append("input_missing_fraction_exceeded")
        if evidence.input_physical_violations:
            reasons.append("input_physical_range_violation")
        if self.cfg.get("require_human_approval", False):
            reasons.append("human_approval_required")
        if self.cfg.get("require_runtime_evidence", False) or any(self.cfg.get(key) is not None for key in ("max_candidate_inference_ms_per_row", "max_candidate_cpu_ms_per_row", "max_process_rss_mb")):
            if not isinstance(evidence.runtime, dict):
                reasons.append("runtime_evidence_missing")
            else:
                for field, threshold, reason in (("candidate_inference_ms_per_row", "max_candidate_inference_ms_per_row", "candidate_inference_latency_exceeded"), ("candidate_cpu_ms_per_row", "max_candidate_cpu_ms_per_row", "candidate_cpu_exceeded"), ("process_rss_mb", "max_process_rss_mb", "process_rss_exceeded")):
                    limit = self.cfg.get(threshold)
                    if limit is None:
                        continue
                    try:
                        value = float(evidence.runtime.get(field))
                    except (TypeError, ValueError):
                        value = None
                    if value is None or not np.isfinite(value) or value < 0:
                        reasons.append(f"runtime_{field}_missing")
                    elif value > limit:
                        reasons.append(reason)
        return GateDecision(accepted=not reasons, reasons=tuple(reasons), action="accept_candidate" if not reasons else "reject_candidate_keep_current")


def gate_stress_cases(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    gate = AdmissionGate({**cfg, "require_human_approval": False})
    n = cfg["min_shadow_rows"]
    cases = {
        "good": AdmissionEvidence(n, .20, .18, .10, .10, .90, np.full(n, .4)),
        "insufficient_evidence": AdmissionEvidence(max(0, n - 1), .20, .10, .10, .05, .95, np.full(max(0, n - 1), .4)),
        "nonfinite": AdmissionEvidence(n, .20, .10, .10, .05, .95, np.full(n, np.nan)),
        "wrong_shape": AdmissionEvidence(n, .20, .10, .10, .05, .95, np.full(max(0, n - 1), .4)),
        "risk_increase": AdmissionEvidence(n, .20, .18, .10, .20, .90, np.full(n, .4)),
        "absolute_risk": AdmissionEvidence(n, .20, .18, .30, .30, .90, np.full(n, .4)),
        "coverage": AdmissionEvidence(n, .20, .18, .10, .10, .70, np.full(n, .4)),
        "physical_range": AdmissionEvidence(n, .20, .10, .10, .05, .95, np.full(n, 10.0)),
        "input_missing": AdmissionEvidence(n, .20, .18, .10, .10, .90, np.full(n, .4), .40, 0),
        "input_physical": AdmissionEvidence(n, .20, .18, .10, .10, .90, np.full(n, .4), 0.0, 1),
        "no_improvement": AdmissionEvidence(n, .20, .199, .10, .10, .90, np.full(n, .4)),
    }
    return [{"case": name, "accepted": (decision := gate.decide(evidence)).accepted, "reasons": list(decision.reasons), "action": decision.action} for name, evidence in cases.items()]
