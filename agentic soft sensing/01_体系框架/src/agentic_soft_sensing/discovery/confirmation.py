"""Held-out synthetic-seed confirmation for the frozen 2.1 feedback policy."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import PROJECT_ROOT, load_yaml
from ..provenance import environment, sha256, utc_now, write_json
from .admission import AdmissionPolicy
from .evolution import _runtime_synthetic, _synthetic_feedback
from .feedback import FeedbackPolicy
from .knowledge import KnowledgeStore


DEFAULT_SEEDS = (201, 202, 203, 204, 205)
SCENARIOS = ("clean", "lag_hidden", "missing_sensor", "sensor_noise", "label_noise", "regime_change")
METHODS = ("A9_fixed_PLS", "F0_raw_rank", "F1_residual", "F2_hybrid", "F3_feedback", "A8_fixed_rules")
POLICY_PATHS = (
    "configs/evolution.yaml",
    "src/agentic_soft_sensing/discovery/admission.py",
    "src/agentic_soft_sensing/discovery/evolution.py",
    "src/agentic_soft_sensing/discovery/features.py",
    "src/agentic_soft_sensing/discovery/feedback.py",
    "src/agentic_soft_sensing/discovery/feedback_workflow.py",
    "src/agentic_soft_sensing/discovery/knowledge.py",
    "src/agentic_soft_sensing/discovery/models.py",
    "src/agentic_soft_sensing/discovery/simulation.py",
)


def parse_seeds(value: str) -> list[int]:
    try:
        seeds = [int(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        raise ValueError("Seeds must be comma-separated integers") from exc
    if len(seeds) < 3 or len(seeds) != len(set(seeds)) or any(seed < 0 for seed in seeds):
        raise ValueError("Provide at least three distinct nonnegative seeds")
    return seeds


def validate_seeds(seeds: list[int], reference_seeds: list[int]) -> None:
    overlap = sorted(set(seeds) & set(reference_seeds))
    if overlap:
        raise ValueError(f"Confirmation seeds overlap the reference seeds: {overlap}")


def policy_hashes(project_root: Path = PROJECT_ROOT) -> dict[str, str]:
    return {path: sha256(project_root / path) for path in POLICY_PATHS}


def policy_fingerprint(hashes: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def validate_policy(reference_manifest: dict[str, Any], current: dict[str, str]) -> None:
    reference = reference_manifest.get("source_hashes", {})
    mismatch = [path for path, digest in current.items() if reference.get(path) != digest]
    if mismatch:
        raise ValueError("Frozen confirmation policy differs from the reference: " + ", ".join(mismatch))
    if reference_manifest.get("policy_revision", {}).get("id") != "stable_fallback_v2":
        raise ValueError("Reference run is not the stable_fallback_v2 policy")


def _stats(values: list[float]) -> dict[str, Any]:
    finite = [float(value) for value in values if value is not None and np.isfinite(value)]
    return {"n": len(finite), "mean": float(np.mean(finite)) if finite else None, "sd": float(np.std(finite)) if finite else None, "min": min(finite) if finite else None, "max": max(finite) if finite else None}


def feedback_summary(rows: list[dict[str, Any]], cohort: str) -> list[dict[str, Any]]:
    out = []
    for scenario in SCENARIOS:
        subset = [row for row in rows if row["scenario"] == scenario]
        for method in METHODS:
            values = [row.get("methods", {}).get(method, {}).get("test", {}).get("rmse") for row in subset]
            out.append({"cohort": cohort, "scenario": scenario, "method": method, **_stats(values)})
    return out


def selection_summary(rows: list[dict[str, Any]], cohort: str) -> list[dict[str, Any]]:
    out = []
    for scenario in SCENARIOS:
        subset = [row for row in rows if row["scenario"] == scenario]
        nonfallback = sum(row["selected_id"] != "fixed_pls" for row in subset)
        out.append({"cohort": cohort, "scenario": scenario, "n": len(subset), "nonfallback": nonfallback, "fallback": len(subset) - nonfallback, "selected_ids": ";".join(sorted({row["selected_id"] for row in subset}))})
    return out


def paired_summary(rows: list[dict[str, Any]], cohort: str) -> list[dict[str, Any]]:
    out = []
    for scenario in SCENARIOS:
        subset = [row for row in rows if row["scenario"] == scenario]
        for baseline in ("A9_fixed_PLS", "F0_raw_rank", "A8_fixed_rules"):
            deltas = []
            for row in subset:
                f3 = row.get("methods", {}).get("F3_feedback", {}).get("test", {}).get("rmse")
                base = row.get("methods", {}).get(baseline, {}).get("test", {}).get("rmse")
                if f3 is not None and base is not None and np.isfinite(f3) and np.isfinite(base):
                    deltas.append(float(f3 - base))
            stats = _stats(deltas)
            out.append({"cohort": cohort, "scenario": scenario, "baseline": baseline, **stats, "wins": sum(value < 0 for value in deltas), "ties": sum(value == 0 for value in deltas), "losses": sum(value > 0 for value in deltas)})
    return out


def runtime_summary(rows: list[dict[str, Any]], cohort: str) -> list[dict[str, Any]]:
    out = []
    for scenario in ("wrong", "good_then_bad"):
        for delay in sorted({row["label_delay_rows"] for row in rows if row["scenario"] == scenario}):
            subset = [row for row in rows if row["scenario"] == scenario and row["label_delay_rows"] == delay]
            def mean(key):
                values = [row["gate"].get(key) for row in subset if row["gate"].get(key) is not None]
                return float(np.mean(values)) if values else None
            out.append({"cohort": cohort, "scenario": scenario, "label_delay_rows": int(delay), "n": len(subset), "shadow_wrong_rows_mean": mean("wrong_live_rows"), "legacy_wrong_rows_mean": mean("legacy_wrong_live_rows"), "shadow_wrong_fraction_mean": mean("wrong_live_fraction"), "legacy_wrong_fraction_mean": mean("legacy_wrong_live_fraction"), "promoted": sum(row["gate"].get("promoted_at") is not None for row in subset), "rolled_back": sum(row["gate"].get("rollback_at") is not None for row in subset), "rejected": sum(row["gate"].get("state") == "rejected" for row in subset)})
    return out


def run_confirmation(reference: Path | None = None, output: Path | None = None, seeds: list[int] | None = None, backend: str = "auto") -> dict[str, Any]:
    reference = Path(reference or PROJECT_ROOT / "reports" / "upgrade_2_0" / "evolution").resolve()
    output = Path(output or reference / "confirmation").resolve()
    if output == reference:
        raise ValueError("Confirmation output must be separate from the reference report")
    if backend not in ("auto", "local", "langgraph"):
        raise ValueError("backend must be auto, local or langgraph")
    seeds = list(DEFAULT_SEEDS if seeds is None else seeds)
    if len(seeds) < 3 or len(seeds) != len(set(seeds)) or any(seed < 0 for seed in seeds):
        raise ValueError("Provide at least three distinct nonnegative seeds")
    manifest_path = reference / "manifest.json"; synthetic_path = reference / "synthetic_results.json"
    if not manifest_path.exists() or not synthetic_path.exists():
        raise FileNotFoundError("Run the 2.1 reference suite before confirmation")
    reference_manifest = json.loads(manifest_path.read_text(encoding="utf-8")); reference_synthetic = json.loads(synthetic_path.read_text(encoding="utf-8"))
    validate_seeds(seeds, reference_synthetic["seeds"])
    hashes = policy_hashes(); validate_policy(reference_manifest, hashes)
    if reference_manifest.get("outer_final_test_accessed") is not False:
        raise ValueError("Reference manifest does not certify a sealed outer final test")
    cfg = load_yaml("evolution.yaml")["evolution"]
    if cfg.get("policy_revision", {}).get("id") != "stable_fallback_v2":
        raise ValueError("Current configuration is not stable_fallback_v2")
    output.mkdir(parents=True, exist_ok=True); started = time.perf_counter()
    knowledge = KnowledgeStore(output / "knowledge.json")
    if knowledge.state["events"]:
        raise ValueError("Confirmation requires an empty synthetic knowledge store; use a fresh output directory")
    policy = replace(FeedbackPolicy(**cfg.get("feedback", {})), **cfg.get("synthetic_feedback", {}))
    runtime_cfg = cfg.get("runtime", {}); admission = AdmissionPolicy(shadow_rows=int(runtime_cfg.get("shadow_rows", 20)), min_improvement=float(runtime_cfg.get("min_improvement", .01)), degradation_tolerance=float(runtime_cfg.get("degradation_tolerance", .10)), cooldown_rows=int(runtime_cfg.get("cooldown_rows", 60)), physical_min=-5, physical_max=5)
    feedback = _synthetic_feedback(seeds, int(cfg.get("synthetic_rows", 1400)), policy, backend, knowledge)
    runtime = _runtime_synthetic(seeds, 900, [int(value) for value in runtime_cfg.get("label_delays", [0, 3, 6])], admission)
    knowledge_meta = knowledge.save()
    ref_feedback = reference_synthetic["feedback"]["rows"]; ref_runtime = reference_synthetic["runtime"]["rows"]
    summary = {"feedback": feedback_summary(ref_feedback, "reference") + feedback_summary(feedback["rows"], "confirmation"), "selection": selection_summary(ref_feedback, "reference") + selection_summary(feedback["rows"], "confirmation"), "paired": paired_summary(ref_feedback, "reference") + paired_summary(feedback["rows"], "confirmation"), "runtime": runtime_summary(ref_runtime, "reference") + runtime_summary(runtime["rows"], "confirmation")}
    manifest = {"run_id": utc_now(), "research_version": cfg["version"], "kind": "held_out_synthetic_seed_confirmation", "reference_run_id": reference_manifest["run_id"], "reference_manifest_sha256": sha256(manifest_path), "reference_synthetic_sha256": sha256(synthetic_path), "reference_seeds": reference_synthetic["seeds"], "seeds": seeds, "synthetic_rows": int(cfg.get("synthetic_rows", 1400)), "runtime_rows": 900, "backend": backend, "resolved_backend": sorted({row["backend"] for row in feedback["rows"]}), "policy_revision": cfg.get("policy_revision", {}), "policy_hashes": hashes, "policy_fingerprint": policy_fingerprint(hashes), "config_sha256": hashes["configs/evolution.yaml"], "environment": environment(), "knowledge": knowledge_meta, "real_data_accessed": False, "outer_final_test_accessed": False, "historical_reports_overwritten": False, "elapsed_seconds": time.perf_counter() - started}
    result = {"manifest": manifest, "reference": {"run_id": reference_manifest["run_id"], "seeds": reference_synthetic["seeds"], "feedback_rows": len(ref_feedback), "runtime_rows": len(ref_runtime)}, "feedback": feedback, "runtime": runtime, "summary": summary}
    write_json(output / "manifest.json", manifest); write_json(output / "confirmation_results.json", result)
    for name, rows in summary.items(): pd.DataFrame(rows).to_csv(output / f"{name}_summary.csv", index=False)
    pd.DataFrame([{ "seed": row["seed"], "scenario": row["scenario"], "selected_id": row["selected_id"], "gate": row["gate"]["decision"], **{method: row.get("methods", {}).get(method, {}).get("test", {}).get("rmse") for method in METHODS} } for row in feedback["rows"]]).to_csv(output / "feedback_seed_rows.csv", index=False)
    pd.DataFrame([{ "seed": row["seed"], "scenario": row["scenario"], "label_delay_rows": row["label_delay_rows"], "state": row["gate"]["state"], "promoted_at": row["gate"]["promoted_at"], "rollback_at": row["gate"]["rollback_at"], "shadow_wrong_rows": row["gate"]["wrong_live_rows"], "legacy_wrong_rows": row["gate"]["legacy_wrong_live_rows"] } for row in runtime["rows"]]).to_csv(output / "runtime_seed_rows.csv", index=False)
    return result
