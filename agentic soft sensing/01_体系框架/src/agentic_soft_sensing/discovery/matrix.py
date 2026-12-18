"""Full 2.0 comparison/ablation entry point; preserves the original frozen test."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import DEFAULT_DATA_ROOT, PROJECT_ROOT, load_yaml
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from .architecture import run_architecture
from .automl import available as automl_available, version as automl_version
from .matrix_real import run_real_matrix
from .matrix_synthetic import run_e1_matrix, run_e4_matrix, run_e5_matrix, run_e6_matrix, run_e7_matrix, run_e8_matrix


def _flatten_real(real: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in real.get("rows", []):
        for name, item in row["strategies"].items():
            if name == "A6_no_transfer_planning":
                rows.append({"release_lag_minutes": row["release_lag_minutes"], "fold": row["fold"], "strategy": name, "selected_id": "T1_direct_median", "source_candidate": item.get("source_candidate"), "holdout_rmse": item["holdout_rmse"], "capability_planner_rmse": item["capability_planner_rmse"], "planner_selection": item.get("planner_selection")})
                continue
            rows.append({"release_lag_minutes": row["release_lag_minutes"], "fold": row["fold"], "strategy": name, "selected_id": item["selected_id"], "validation_rmse": item.get("validation_rmse", {}).get("mean"), "holdout_rmse": item.get("holdout_rmse", {}).get("mean"), "holdout_rmse_std": item.get("holdout_rmse", {}).get("std"), "holdout_r2": item.get("holdout_r2", {}).get("mean"), "feature_count": item.get("feature_count"), "seeds": ",".join(map(str, item.get("seeds", []))), "gate": row["gate"]["decision"] if name == "A0_full_agent" else None})
    return rows


def _flatten_e6(real: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in real.get("E6", []):
        for asset_type, asset in (("manual", row), ("agent_asset", row.get("agent_asset_e6", {}))):
            for method, value in asset.get("methods", {}).items():
                rows.append({"release_lag_minutes": row["release_lag_minutes"], "fold": row["fold"], "asset_type": asset_type, "source_candidate": asset.get("source_candidate"), "reconstruction_feature": asset.get("reconstruction_feature"), "method": method, **value})
    return rows


def _flatten_e7(real: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for row in real.get("E7", []):
        for method, value in row["methods"].items():
            rows.append({"release_lag_minutes": row["release_lag_minutes"], "fold": row["fold"], "method": method, **value, "rollback_at": row["gate"]["rollback_at"] if method == "gated" else None, "rollback_success": row["gate"]["rollback_success"] if method == "gated" else None, "wrong_live_fraction": row["gate"]["wrong_live_fraction"] if method == "gated" else None, "wrong_update_rate": row["gate"]["wrong_update_rate"] if method == "gated" else None})
    return rows


def _flatten_synthetic(synthetic: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for method, value in synthetic["E1"]["summary"].items(): rows.append({"experiment": "E1", "method": method, **value})
    for row in synthetic["E1"]["interventions"]["rows"]:
        rows.append({"experiment": "E1_intervention", "seed": row["seed"], "scenario": row["scenario"], "method": "baseline", "rmse": row["baseline"]["test"]["rmse"], "intervention_applied": row["intervention_applied"]})
        rows.append({"experiment": "E1_intervention", "seed": row["seed"], "scenario": row["scenario"], "method": "intervention", "rmse": row["intervention"]["test"]["rmse"], "intervention_applied": row["intervention_applied"]})
    for row in synthetic["E4"]["rows"]:
        for method, value in row["methods"].items(): rows.append({"experiment": "E4", "seed": row["seed"], "method": method, "rmse": value["test"]["rmse"], "constraint_violation_rate": value.get("constraint_violation_rate")})
    for row in synthetic["E5"]["rows"]:
        for method, value in row["methods"].items(): rows.append({"experiment": "E5", "seed": row["seed"], "scenario": row["scenario"], "method": method, "rmse": value["metrics"]["rmse"], "label_delay_rows": row["label_delay_rows"], "effective_label_delay_rows": row.get("effective_label_delay_rows", max(row["label_delay_rows"], 1)), **row["event_metrics"]})
    for row in synthetic["E5"]["routing"]:
        for method, value in row["metrics"].items(): rows.append({"experiment": "E5_routing", "seed": row["seed"], "method": method, **value})
    for row in synthetic["E6"]["rows"]:
        for method, value in row["methods"].items(): rows.append({"experiment": "E6", "seed": row["seed"], "scenario": row["scenario"], "target_label_budget": row["target_label_budget"], "method": method, **value, "strategy_selection_quality": row.get("strategy_selection_quality", {}).get("regret_rmse") if method == "capability_planner" else None})
    for row in synthetic["E6"]["input_rows"]:
        for method, value in row["methods"].items(): rows.append({"experiment": "E6_input", "seed": row["seed"], "scenario": row["scenario"], "method": method, **value})
    for row in synthetic["E7"]["rows"]:
        for method, value in row["methods"].items(): rows.append({"experiment": "E7", "seed": row["seed"], "label_delay_rows": row["label_delay_rows"], "effective_label_delay_rows": row.get("effective_label_delay_rows", max(row["label_delay_rows"], 1)), "method": method, **value, "rollback_success": row["gate"]["rollback_success"] if method == "gated" else None, "wrong_live_fraction": row["gate"]["wrong_live_fraction"] if method == "gated" else None, "wrong_update_rate": row["gate"]["wrong_update_rate"] if method == "gated" else None})
    for row in synthetic["E8"]["rows"]:
        for key, value in row.items():
            if key.startswith("A") and isinstance(value, dict) and "test" in value: rows.append({"experiment": "E8", "seed": row["seed"], "method": key, "rmse": value["test"]["rmse"]})
            elif key == "A5_no_validator_sandbox": rows.append({"experiment": "E8", "seed": row["seed"], "method": key, **value})
    return rows


def run_matrix(data_root: Path = DEFAULT_DATA_ROOT, output: Path | None = None, suite: str = "all", backend: str = "auto") -> dict[str, Any]:
    if suite not in ("all", "real", "synthetic", "architecture"):
        raise ValueError("suite must be all, real, synthetic or architecture")
    cfg = load_yaml("discovery.yaml")["discovery"]; matrix_cfg = cfg.get("matrix", {})
    output = output or (PROJECT_ROOT / matrix_cfg.get("output", "reports/upgrade_2_0/full_matrix")); output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter(); seeds = [int(x) for x in cfg.get("simulation", {}).get("seeds", [101, 102, 103])]; n = int(cfg.get("simulation", {}).get("rows", 1400))
    if not automl_available() and suite in ("all", "real", "synthetic"):
        raise RuntimeError("Full matrix requires external AutoML comparator: pip install -e '.[automl]'")
    synthetic = None; real = None; architecture = None
    if suite in ("all", "synthetic"):
        synthetic = {"E1": run_e1_matrix(seeds, n), "E4": run_e4_matrix(seeds, n), "E5": run_e5_matrix(seeds, n=1200, label_delay=3), "E6": run_e6_matrix(seeds, tuple(int(x) for x in matrix_cfg.get("transfer_label_budgets", [0, 20, 100, 200]))), "E7": run_e7_matrix(seeds, n=900, delays=tuple(int(x) for x in matrix_cfg.get("runtime_label_delays_rows", [0, 3, 6]))), "E8": run_e8_matrix(seeds, n, float(matrix_cfg.get("synthetic_automl_seconds", 4))), "seeds": seeds, "scope": "controlled synthetic/known truth only; no field or cross-device claim"}
    if suite in ("all", "real"):
        real = run_real_matrix(data_root, cfg, output, backend=backend)
    if suite in ("all", "architecture"):
        architecture = {"normal": run_architecture(backend=backend, seed=101), "failure": run_architecture(backend=backend, seed=101, fail_role="feature_discovery"), "scope": "end-to-end 9-role Agentic architecture plus capability asset tool; failure safety demonstrated"}
    manifest = {"run_id": utc_now(), "research_version": "2.0.0-matrix", "suite": suite, "backend": backend, "data_root": str(data_root), "data_sha256": real.get("data_sha256") if real else None, "plan_sha256": sha256((PROJECT_ROOT / cfg["plan_file"]).resolve()) if (PROJECT_ROOT / cfg["plan_file"]).exists() else None, "config_sha256": sha256(PROJECT_ROOT / "configs" / "discovery.yaml"), "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "automl": {"library": "FLAML", "version": automl_version(), "available": automl_available()}, "outer_final_test_accessed": False, "outer_label_values_materialized": False, "selection_protocol": "nested chronological folds inside original training; model/feature selection uses inner validation only; holdouts disjoint and future", "elapsed_seconds": time.perf_counter() - started, "historical_reports_overwritten": False}
    result = {"manifest": manifest, "config": cfg, "real": real, "synthetic": synthetic, "architecture": architecture}
    from .matrix_report import _coverage, write_matrix_report
    write_json(output / "matrix_results.json", result); write_json(output / "manifest.json", manifest); write_json(output / "coverage.json", _coverage(result))
    if real:
        write_json(output / "real_results.json", real); write_json(output / "capability_assets.json", real["assets"])
        pd.DataFrame(_flatten_real(real)).to_csv(output / "real_e8.csv", index=False)
        pd.DataFrame(_flatten_e6(real)).to_csv(output / "real_e6.csv", index=False)
        pd.DataFrame(_flatten_e7(real)).to_csv(output / "real_e7.csv", index=False)
        pd.DataFrame(real["candidates"]).to_csv(output / "real_candidates.csv", index=False)
        (output / "trace.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in real["trace"]) + "\n", encoding="utf-8")
    if synthetic:
        write_json(output / "synthetic_results.json", synthetic); pd.DataFrame(_flatten_synthetic(synthetic)).to_csv(output / "synthetic_summary.csv", index=False)
    if architecture:
        write_json(output / "architecture.json", architecture)
    write_matrix_report(output, result)
    return result
