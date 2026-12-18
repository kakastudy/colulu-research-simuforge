"""Unified 2.0 capability package and process-knowledge contract."""

from typing import Any

import numpy as np
import pandas as pd

from .contracts import CapabilityAsset, TRANSFER_ORDER


def process_knowledge(frame: pd.DataFrame, tolerance: float = .05) -> dict[str, Any]:
    values = frame["pressure_balance_residual"].to_numpy(dtype=float) if "pressure_balance_residual" in frame else np.array([])
    finite = values[np.isfinite(values)]
    return {"version": "2.0.0", "source": "Mendeley data dictionary; process relations are hypotheses", "industrial_causality_validated": False, "relations": [{"id": "pressure_balance", "expression": "dP - dPu - dPl", "unit": "kgf_per_cm2", "tolerance": tolerance, "finite_rows": int(len(finite)), "median_abs_residual": float(np.median(np.abs(finite))) if len(finite) else None, "violation_rate": float(np.mean(np.abs(finite) > tolerance)) if len(finite) else None}, {"id": "temperature_groups", "expression": "Tt1:Tt4 and Tp1:Tp10 spread/mean", "validated": False}, {"id": "oxygen_blast_ratio", "expression": "Fo/(60*Fb)", "validated": False}], "failure_boundaries": ["no external process mapping", "no industrial causal validation", "unknown R unit remains unknown"]}


def build_asset(lag: int, data_contract: dict[str, Any], selected: dict[str, Any], feature_names: list[str], registry: dict[str, Any], knowledge: dict[str, Any], budget: dict[str, Any], gate: dict[str, Any] | None = None) -> CapabilityAsset:
    spec = selected["spec"]
    operators = sorted({registry.get("features", {}).get(name, {}).get("operator", "op.base") for name in feature_names})
    return CapabilityAsset(
        capability_id=f"mendeley_si_discovery_lag_{lag}", version="2.0.0-research",
        observation={**data_contract, "release_lag_minutes": lag, "release_lag_is_assumption": True},
        feature={"set": spec["feature_set"], "names": feature_names, "count": len(feature_names), "registry_version": registry.get("version", "2.0.0")},
        model={"id": spec["model"], "candidate_id": spec["id"], "params": spec.get("params", {}), "seed": selected["seed"], "artifact": None},
        operator={"ids": operators, "versions": {op: registry.get("operators", {}).get(op, {}).get("version", "1.0.0") for op in operators}},
        process_knowledge=knowledge,
        strategy={"transfer_order": list(TRANSFER_ORDER), "fallback": "fixed_pls", "budget": budget, "deployment_allowed": False, "gate": gate or {}},
        evidence={"validation": selected["validation"], "test": None, "cross_device_validated": False, "field_deployment": False, "failure_boundaries": ["single_asset_time_holdout", "label_release_lag_is_assumption", "no external validation", "no LLM gain claim"]},
    )
