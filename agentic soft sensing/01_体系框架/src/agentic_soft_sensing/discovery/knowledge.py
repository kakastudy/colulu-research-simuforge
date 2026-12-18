"""Versioned, time-filtered failure/feature knowledge for feedback discovery."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from ..provenance import sha256, utc_now, write_json


class KnowledgeStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.state = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"version": "2.1.0-feedback", "events": []}
        if self.state.get("version") != "2.1.0-feedback" or not isinstance(self.state.get("events"), list):
            raise ValueError("Unsupported feedback knowledge store")

    def snapshot(self, asset_key: str, cutoff: str | pd.Timestamp) -> dict[str, Any]:
        cutoff = pd.Timestamp(cutoff)
        latest = {}
        for event in self.state["events"]:
            if event["asset_key"] == asset_key and pd.Timestamp(event["available_at"]) <= cutoff:
                latest[event["key"]] = event
        events = list(latest.values())
        failures = {}
        for event in events:
            candidate = event.get("candidate", "")
            if event.get("decision") == "rejected" and not candidate.startswith("F0_"):
                family = candidate.split("_", 1)[0]
                for feature in event.get("features", []):
                    failures.setdefault(feature, set()).add((event["fold"], family))
        counts = {feature: len(items) for feature, items in failures.items()}
        demote = sorted(f for f, n in counts.items() if n >= 2)
        return {"event_count": len(events), "asset_key": asset_key, "cutoff": str(cutoff), "events": events, "feature_failures": dict(sorted(counts.items())), "demote_features": demote, "holdout_used": False}

    def upsert(self, asset_key: str, fold: str, candidate: str, available_at: str | pd.Timestamp, decision: str, features: list[str], reasons: list[str], evidence: dict[str, Any]) -> dict[str, Any]:
        if decision not in ("accepted", "rejected", "fallback", "shadow_only"):
            raise ValueError("Unknown knowledge decision")
        key = f"{asset_key}:{fold}:{candidate}"
        event = {"key": key, "asset_key": asset_key, "fold": fold, "candidate": candidate, "available_at": str(pd.Timestamp(available_at)), "decision": decision, "features": list(features), "reasons": list(reasons), "evidence": evidence, "updated_at": utc_now(), "holdout_used": False}
        self.state["events"] = [row for row in self.state["events"] if row["key"] != key]
        self.state["events"].append(event)
        return event

    def save(self) -> dict[str, str | int]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.path, self.state)
        return {"path": str(self.path), "sha256": sha256(self.path), "event_count": len(self.state["events"])}
