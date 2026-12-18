import json
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import load_yaml
from ..provenance import write_json
from ..reports.p3_external_writer import write_p3_external_report
from .readiness import current_external_readiness


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def run_p3_external(data_root: Path, output_dir: Path, trace=None) -> dict[str, Any]:
    """Public evidence, local raw-data audit and readiness only; never trains or merges."""
    cfg = load_yaml("p3_external.yaml")["p3_external"]
    gate = current_external_readiness(data_root, cfg["minimum_rows"], cfg["minimum_shared_features"])
    result = {"phase": cfg["phase"], "evidence_kind": cfg["evidence_kind"], "config": cfg, "gate": gate, "external_readiness": gate, "execution_authorized": gate["execution_authorized"], "cross_device_run": False, "cross_process_run": False, "training_performed": False, "merge_performed": False, "note": "Readiness and public/local evidence only; a ready gate does not execute an external experiment."}
    if trace:
        trace.event("p3_external_readiness", "completed", gate_status=gate["status"], blockers=gate.get("blockers", []), execution_authorized=gate["execution_authorized"], training_performed=False, merge_performed=False)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "p3_external_readiness.json", result)
    _csv(output_dir / "p3_external_checks.csv", gate.get("checks", []))
    _csv(output_dir / "p3_external_feature_candidates.csv", cfg["feature_candidates"])
    _csv(output_dir / "p3_external_actions.csv", cfg["actions"])
    write_p3_external_report(output_dir / "P3_EXTERNAL_READINESS.md", result)
    return result
