from dataclasses import asdict
from typing import Any

from ..contracts import ModelCard
from .strategies import model_fingerprint


class LifecycleManager:
    def __init__(self, base_model, base_version: str = "v0_base", model_id: str = "ridge", training_domain: dict[str, Any] | None = None):
        self.current = base_model
        self.stable = base_model
        self.current_version = base_version
        self.stable_version = base_version
        self.model_id = model_id
        self.cards = {base_version: ModelCard(model_id, base_version, {"status": "stable", "source": "training_only"}, training_domain or {}, {"physical_target": "configured_by_gate"}, artifact={"fingerprint": model_fingerprint(base_model)})}
        self.history = [{"action": "initial", "version": base_version, "fingerprint": model_fingerprint(base_model), "stable": True}]
        self.human_interventions = 0

    def deploy(self, model, version: str, evidence: dict[str, Any]) -> None:
        previous = self.current_version
        if previous in self.cards and previous != self.stable_version:
            self.cards[previous].manifest["status"] = "superseded"
        self.current = model
        self.current_version = version
        fingerprint = model_fingerprint(model)
        domain = {key: evidence[key] for key in ("fit_rows", "fit_start", "fit_end") if key in evidence}
        self.cards[version] = ModelCard(self.model_id, version, {"status": "deployed", "source": "released_history"}, domain, {"physical_target": "configured_by_gate"}, evaluation_history=[evidence], artifact={"fingerprint": fingerprint}, evidence=evidence)
        self.history.append({"action": "deploy", "version": version, "previous_version": previous, "fingerprint": fingerprint, "evidence": evidence})

    def rollback(self, reason: str, evidence: dict[str, Any] | None = None) -> None:
        previous = self.current_version
        if previous in self.cards and previous != self.stable_version:
            self.cards[previous].manifest["status"] = "rolled_back"
        self.current = self.stable
        self.current_version = self.stable_version
        self.history.append({"action": "rollback", "version": self.stable_version, "previous_version": previous, "fingerprint": model_fingerprint(self.stable), "reason": reason, "evidence": evidence or {}})

    def reject(self, version: str, reasons: tuple[str, ...]) -> None:
        self.history.append({"action": "reject", "version": version, "reasons": list(reasons), "kept_version": self.current_version})

    def request_human_review(self, version: str, reason: str) -> None:
        self.history.append({"action": "human_review_requested", "version": version, "reason": reason, "kept_version": self.current_version})

    def record_human_decision(self, version: str, decision: str, actor: str) -> None:
        self.human_interventions += 1
        self.history.append({"action": "human_decision", "version": version, "decision": decision, "actor": actor})

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.history]

    def cards_snapshot(self) -> list[dict[str, Any]]:
        return [asdict(card) for card in self.cards.values()]
