"""Feedback-enabled 2.0 graph; independent validator is always last."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pandas as pd

from .feedback import FeedbackPolicy, run_feedback_discovery
from .features import rank_features
from .workflow import DiscoveryWorkflow, independent_gate


ORDER = ("data_intelligence", "predictability", "feature_discovery", "model_architect", "capability", "feedback_knowledge", "independent_validator")


def run_feedback_workflow(train: pd.DataFrame, val: pd.DataFrame, base_names: list[str], dynamic_names: list[str], baseline: dict[str, Any], policy: FeedbackPolicy, prior: dict[str, Any], gate_cfg: dict[str, Any], backend: str = "auto", asset_key: str = "unknown", fold: str = "unknown", fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    fallback = fallback or baseline
    fallback_id = fallback.get("spec", {}).get("id", "fixed_pls")
    def data(p):
        if train.target_time.max() >= val.target_time.min():
            raise ValueError("Feedback train/validation overlap")
        if not set(base_names).issubset(train.columns) or not set(dynamic_names).issubset(train.columns):
            raise ValueError("Feedback feature contract mismatch")
        return {"contract": {"asset_key": asset_key, "fold": fold, "train_rows": len(train), "validation_rows": len(val), "train_end": str(train.target_time.max()), "validation_end": str(val.target_time.max()), "holdout_passed_to_workflow": False}}

    def predictability(p):
        return {"baseline": baseline, "baseline_id": "fixed_pls"}

    def feature(p):
        return {"raw_ranking": rank_features(train, dynamic_names)[:policy.feature_expand_k]}

    def model(p):
        return {"feedback": run_feedback_discovery(train, val, base_names, dynamic_names, baseline, policy, p["raw_ranking"], prior, fallback)}

    def capability(p):
        f = p["feedback"]; selected = f["selected_id"]
        return {"candidate": f["candidates"].get(selected, fallback), "selected_id": selected, "capability": {"candidate_id": selected, "features": f["candidates"].get(selected, {}).get("features", base_names), "deployment_allowed": False}}

    def knowledge(p):
        f = p["feedback"]
        events = []
        for cid, candidate in f["candidates"].items():
            events.append({"candidate": cid, "decision": "accepted" if candidate["gate"]["accepted"] else "rejected", "features": candidate["features"], "reasons": candidate["gate"]["reasons"], "validation_rmse": candidate["validation"]["rmse"]})
        return {"knowledge_events": events}

    def validator(p):
        f = p["feedback"]; selected = p["selected_id"]
        candidate = p["candidate"] if selected != fallback_id else None
        gate = independent_gate(candidate, fallback, gate_cfg) if candidate is not None else {"decision": "keep_baseline", "reasons": ["no_candidate_passed_feedback_gate"], "deployment_allowed": False}
        if candidate is not None: candidate["independent_gate"] = gate
        if gate["decision"] == "keep_baseline" and candidate is not None:
            candidate["independent_rejected"] = True
            for event in p.get("knowledge_events", []):
                if event["candidate"] == selected:
                    event["decision"] = "rejected"
                    event["reasons"] = list(dict.fromkeys([*event.get("reasons", []), *[f"independent_gate:{reason}" for reason in gate["reasons"]]]))
            events = f["ledger"]["events"]; previous = events[-1]["sha256"] if events else None
            event = {"sequence": len(events)+1, "event": "independent_reject", "candidate": selected, "reasons": gate["reasons"], "holdout_used": False, "previous_sha256": previous}
            event["sha256"] = hashlib.sha256(json.dumps(event, sort_keys=True, default=str).encode()).hexdigest(); events.append(event)
            f["ledger"]["event_count"] = len(events); f["ledger"]["head_sha256"] = event["sha256"]
            selected = fallback_id; candidate = fallback
        return {"selected_id": selected, "candidate": candidate if candidate is not None else fallback, "gate": gate, "selection_locked_before_holdout": True}

    roles = {"data_intelligence": data, "predictability": predictability, "feature_discovery": feature, "model_architect": model, "capability": capability, "feedback_knowledge": knowledge, "independent_validator": validator}
    state = DiscoveryWorkflow(roles, backend=backend, order=ORDER).run({})
    if state.get("error"):
        raise RuntimeError(f"Feedback workflow failed at {state['error']['node']}: {state['error']['message']}")
    return state
