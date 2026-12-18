import json
from pathlib import Path
from typing import Any

from ..provenance import utc_now


class TraceRecorder:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")

    def event(self, stage: str, status: str, **details: Any) -> None:
        record = {"timestamp": utc_now(), "stage": stage, "status": status, **details}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n")


class DeterministicWorkflow:
    """Phase 1 orchestration. Later phases can plug in transfer/adaptation planners behind this interface."""

    def __init__(self, trace: TraceRecorder):
        self.trace = trace

    def run(self, stage: str, function, **kwargs):
        self.trace.event(stage, "started", **kwargs)
        try:
            result = function()
        except Exception as exc:
            self.trace.event(stage, "failed", error_type=type(exc).__name__, error=str(exc))
            raise
        self.trace.event(stage, "completed")
        return result
