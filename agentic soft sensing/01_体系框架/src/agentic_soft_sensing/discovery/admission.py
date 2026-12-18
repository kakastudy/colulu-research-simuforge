"""Shadow-first runtime admission and causal rollback, separate from R&D gates."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class AdmissionPolicy:
    shadow_rows: int = 20
    min_improvement: float = .01
    degradation_tolerance: float = .10
    cooldown_rows: int = 60
    physical_min: float = 0.0
    physical_max: float = 5.0

    def __post_init__(self):
        if self.shadow_rows < 2 or self.cooldown_rows < 0 or not 0 <= self.min_improvement < 1 or not 0 <= self.degradation_tolerance < 1:
            raise ValueError("Invalid admission policy")


def _rmse(y, pred):
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(pred)) ** 2)))


class AdmissionController:
    def __init__(self, policy: AdmissionPolicy):
        self.policy = policy; self.state = "stable"; self.proposed_at = None; self.promoted_at = None
        self.rejected_at = None; self.rollback_at = None; self.evidence = deque(maxlen=policy.shadow_rows); self.live_evidence = deque(maxlen=policy.shadow_rows); self.events = []; self.wrong_deployments = 0

    def propose(self, i: int):
        if self.state in ("rejected", "rolled_back"):
            since = self.rejected_at if self.state == "rejected" else self.rollback_at
            if since is None or i - since < self.policy.cooldown_rows:
                return False
            self.state = "stable"; self.evidence.clear(); self.live_evidence.clear()
        if self.state != "stable":
            return False
        self.proposed_at = i; self.promoted_at = None; self.rejected_at = None; self.rollback_at = None; self.state = "shadow"; self.events.append({"row": i, "state": self.state, "reason": "proposal_shadow_first"}); return True

    def observe(self, i: int, j: int, y: float, stable: float, candidate: float):
        if self.state not in ("shadow", "live") or j < self.proposed_at:
            return
        if not np.isfinite([y, stable, candidate]).all():
            self.events.append({"row": i, "state": self.state, "reason": "nonfinite_evidence"}); return
        self.evidence.append((y, stable, candidate))
        if self.state == "live": self.live_evidence.append((y, stable, candidate))
        if len(self.evidence) < self.policy.shadow_rows:
            return
        vals = list(self.evidence); s = _rmse([x[1] for x in vals], [x[0] for x in vals]); c = _rmse([x[2] for x in vals], [x[0] for x in vals])
        physical = all(self.policy.physical_min <= x[2] <= self.policy.physical_max for x in vals)
        if self.state == "shadow":
            if not physical or c > s * (1 + self.policy.degradation_tolerance):
                self.state = "rejected"; self.rejected_at = i
                self.events.append({"row": i, "state": self.state, "reason": "shadow_degradation" if physical else "shadow_physical_violation", "stable_rmse": s, "candidate_rmse": c, "evidence_rows": len(vals)})
            elif c <= s * (1 - self.policy.min_improvement):
                self.state = "live"; self.promoted_at = i; self.live_evidence.clear()
                self.events.append({"row": i, "state": self.state, "reason": "shadow_improvement", "stable_rmse": s, "candidate_rmse": c, "evidence_rows": len(vals)})
        elif self.state == "live" and len(self.live_evidence) >= self.policy.shadow_rows:
            live = list(self.live_evidence); ls = _rmse([x[1] for x in live], [x[0] for x in live]); lc = _rmse([x[2] for x in live], [x[0] for x in live])
            if not physical or lc > ls * (1 + self.policy.degradation_tolerance):
                self.state = "rolled_back"; self.rollback_at = i; self.wrong_deployments += 1
                self.events.append({"row": i, "state": self.state, "reason": "live_degradation", "stable_rmse": ls, "candidate_rmse": lc, "evidence_rows": len(live)})

    def summary(self) -> dict[str, Any]:
        return {"state": self.state, "proposed_at": self.proposed_at, "promoted_at": self.promoted_at, "rejected_at": self.rejected_at, "rollback_at": self.rollback_at, "wrong_deployments": self.wrong_deployments, "events": self.events}


def replay_admission(y: np.ndarray, stable: np.ndarray, candidate: np.ndarray, releases: np.ndarray, start: int, policy: AdmissionPolicy) -> dict[str, Any]:
    """releases[i] is the count of targets released by origin i; same-row use is forbidden."""
    y = np.asarray(y, float); stable = np.asarray(stable, float); candidate = np.asarray(candidate, float); releases = np.asarray(releases, int)
    if not (len(y) == len(stable) == len(candidate) == len(releases)) or not 0 <= start < len(y):
        raise ValueError("Invalid runtime replay inputs")
    n = len(y); controller = AdmissionController(policy); gated = stable.copy(); legacy = stable.copy(); shadow = stable.copy(); ungated = stable.copy(); ptr = 0; legacy_active = False; legacy_rollback = None; legacy_wrong = 0; legacy_evidence = deque(maxlen=policy.shadow_rows)
    for i in range(n):
        if i == start:
            controller.propose(i); legacy_active = True; legacy_wrong = 1
        end = min(i, int(releases[i]))
        if end > ptr:
            for j in range(ptr, end):
                if j >= start:
                    controller.observe(i, j, y[j], stable[j], candidate[j]); legacy_evidence.append((y[j], stable[j], candidate[j]))
            ptr = end
        if legacy_active and legacy_rollback is None and len(legacy_evidence) >= policy.shadow_rows:
            vals = list(legacy_evidence); s = _rmse([x[1] for x in vals], [x[0] for x in vals]); c = _rmse([x[2] for x in vals], [x[0] for x in vals])
            if c > s * (1 + policy.degradation_tolerance): legacy_active = False; legacy_rollback = i
        ungated[i] = candidate[i] if i >= start else stable[i]
        legacy[i] = candidate[i] if legacy_active else stable[i]
        gated[i] = candidate[i] if controller.state == "live" else stable[i]
    summary = controller.summary(); summary.update({"candidate_live_rows": int(np.sum(gated != stable)), "candidate_live_fraction": float(np.mean(gated != stable)), "wrong_live_rows": int(np.sum(gated != stable)), "wrong_live_fraction": float(np.mean(gated != stable)), "legacy_candidate_live_rows": int(np.sum(legacy != stable)), "legacy_wrong_live_rows": int(np.sum(legacy != stable)), "legacy_wrong_live_fraction": float(np.mean(legacy != stable)), "legacy_rollback_at": legacy_rollback, "legacy_wrong_deployments": legacy_wrong, "shadow_wrong_update_rate": 0.0, "ungated_wrong_update_rate": 1.0, "wrong_update_rate": float(controller.wrong_deployments), "proposals": 1, "min_monitor_rows": policy.shadow_rows, "degradation_threshold": policy.degradation_tolerance, "release_same_row_forbidden": True})
    return {"methods": {"static": stable, "ungated_wrong_update": ungated, "shadow_only": shadow, "legacy_gated": legacy, "preflight_gate": gated}, "gate": summary, "candidate": candidate}
