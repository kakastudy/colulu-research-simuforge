"""2.0 E1–E3 real discovery pipeline and consolidated experiment entry point."""

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from ..config import DEFAULT_DATA_ROOT, PROJECT_ROOT, load_yaml
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..data.splits import chronological_split
from ..evaluation.metrics import metrics
from ..models.baselines import predict_flat
from ..provenance import environment, sha256, source_hashes, utc_now, write_json
from .capability import build_asset, process_knowledge
from .contracts import Budget
from .diagnosis import diagnose_real
from .features import DYNAMIC_LABEL, PROCESS_FEATURES, build_dynamic_features, feature_groups, operator_registry, rank_features
from .models import feature_trial_specs, fit_candidate, fixed_specs, model_trial_specs, strategy_candidates
from .synthetic_experiments import run_synthetic
from .workflow import DiscoveryWorkflow, LLMHypothesisPlanner, RuleHypothesisPlanner, enforce_budget, independent_gate


def _cap(names: list[str], limit: int) -> list[str]:
    return list(dict.fromkeys(names))[:limit]


def build_feature_sets(base_names: list[str], dynamic_names: list[str], ranked: list[dict[str, Any]], hypotheses: list[dict[str, Any]], cfg: dict[str, Any], budget: Budget) -> dict[str, list[str]]:
    groups = feature_groups(dynamic_names)
    top_k = int(cfg.get("top_k", 12)); max_count = budget.max_feature_count
    ranked = ranked[:budget.max_feature_candidates]
    selected = {group: [row["feature"] for row in ranked if row["feature"] in names][:top_k] for group, names in groups.items()}
    manual = []
    for sensor in cfg.get("manual_sensors", ["Th", "Fb", "CO2", "H2", "dP", "R"]):
        for prefix in ("lag3h", "lag6h", "mean12h", "diff6h"):
            name = f"{prefix}__{sensor}"
            if name in dynamic_names:
                manual.append(name)
    manual += [n for n in DYNAMIC_LABEL if n in dynamic_names] + [n for n in PROCESS_FEATURES if n in dynamic_names]
    agent = []
    for h in hypotheses:
        for group in h.get("feature_groups", []):
            if group in ("label_history", "process"):
                agent += groups.get(group, [])
            else:
                agent += selected.get(group, [])
    sets = {"base": list(base_names), "manual": _cap([*base_names, *manual], max_count), "label_history": _cap([*base_names, *groups["label_history"]], max_count), "sensor_lag": _cap([*base_names, *selected["sensor_lag"]], max_count), "sensor_rolling": _cap([*base_names, *selected["sensor_rolling"]], max_count), "process": _cap([*base_names, *groups["process"]], max_count), "agent_union": _cap([*base_names, *agent], max_count)}
    return sets


def _mean_metric(rows: list[dict[str, Any]], split: str, metric: str) -> dict[str, Any]:
    values = [r[split][metric] for r in rows if r.get(split) and r[split].get(metric) is not None]
    return {"mean": float(np.mean(values)) if values else None, "std": float(np.std(values)) if values else None, "seeds": [r["seed"] for r in rows if r.get(split) and r[split].get(metric) is not None], "n": len(values)}


def _select(ids: list[str], results: dict[str, list[dict[str, Any]]], baseline_id: str, margin: float = .005) -> dict[str, Any]:
    candidates = []
    for candidate_id in list(dict.fromkeys([*ids, baseline_id])):
        rows = results.get(candidate_id, [])
        if rows:
            score = _mean_metric(rows, "validation", "rmse")["mean"]
            candidates.append({"id": candidate_id, "rows": rows, "rmse": score, "feature_count": rows[0]["feature_count"]})
    if not candidates:
        raise ValueError("No candidates available for selection")
    baseline = next(x for x in candidates if x["id"] == baseline_id)
    best = min(candidates, key=lambda x: (x["rmse"], x["feature_count"], x["id"]))
    if best["id"] == baseline_id or best["rmse"] > baseline["rmse"] * (1 - margin):
        return {"selected_id": baseline_id, "selected_rows": baseline["rows"], "best_id": best["id"], "best_rmse": best["rmse"], "baseline_id": baseline_id, "baseline_rmse": baseline["rmse"], "reason": "keep_baseline_validation_margin_not_met"}
    return {"selected_id": best["id"], "selected_rows": best["rows"], "best_id": best["id"], "best_rmse": best["rmse"], "baseline_id": baseline_id, "baseline_rmse": baseline["rmse"], "reason": "validation_winner"}


def _selection_summary(selection: dict[str, Any]) -> dict[str, Any]:
    rows = selection["selected_rows"]
    return {"selected_id": selection["selected_id"], "best_id": selection["best_id"], "baseline_id": selection.get("baseline_id"), "baseline_rmse": selection.get("baseline_rmse"), "reason": selection["reason"], "validation_rmse": _mean_metric(rows, "validation", "rmse"), "validation_r2": _mean_metric(rows, "validation", "r2"), "feature_count": rows[0]["feature_count"], "seeds": [r["seed"] for r in rows]}


def _roles(cfg: dict[str, Any], planner, budget: Budget, dev_only: bool) -> dict[str, Any]:
    def data_intelligence(p):
        train, val, test = p["train"], p["validation"], p["test"]
        if train.target_time.max() >= val.target_time.min() or val.target_time.max() >= test.target_time.min():
            raise ValueError("Temporal split overlap")
        if not set(p["base_names"]).issubset(train.columns):
            raise ValueError("Base feature contract mismatch")
        contract = {"dataset_id": "mendeley_blast_furnace", "asset_id": "evraz_zsmk_blast_furnace", "target": "hot_metal_si", "target_unit": "percent", "horizon_minutes": 60, "sensor_delay_minutes": 0, "release_lag_minutes": p["lag"], "release_lag_is_assumption": True, "timezone": "unknown", "split": p["split_summary"], "common_targets": p["common_targets"], "data_sha256": p["data_sha256"], "test_sealed_until_independent_validation": True}
        return {"contract": contract}

    def predictability(p):
        base = next(s for s in fixed_specs() if s.id == "fixed_pls")
        fitted = fit_candidate(base, p["train"], p["validation"], p["base_names"], 42)
        diagnosis = diagnose_real(p["train"], p["validation"], p["base_names"], p["dynamic_names"], fitted["validation_predictions"], {**cfg.get("feature", {}), **cfg.get("process", {})})
        return {"diagnosis": diagnosis, "fixed_pls": fitted}

    def process_role(p):
        dev = pd.concat([p["train"], p["validation"]], ignore_index=True)
        return {"process_knowledge": process_knowledge(dev, float(cfg.get("process", {}).get("pressure_balance_tolerance", .05)))}

    def feature_role(p):
        ranked = rank_features(p["train"], p["dynamic_names"], min_nonmissing=float(cfg.get("feature", {}).get("min_nonmissing", .8)))
        hypotheses = [h.to_dict() for h in planner.propose(p["diagnosis"])]
        feature_cfg = {**cfg.get("feature", {}), "manual_sensors": cfg.get("process", {}).get("manual_sensors", [])}
        sets = build_feature_sets(p["base_names"], p["dynamic_names"], ranked, hypotheses, feature_cfg, budget)
        return {"ranked_features": ranked, "hypotheses": hypotheses, "feature_sets": sets, "registry": operator_registry(p["bundle"], [*p["base_names"], *p["dynamic_names"]])}

    def model_role(p):
        results: dict[str, list[dict[str, Any]]] = {}
        for spec in fixed_specs():
            if spec.id == "fixed_pls":
                results[spec.id] = [p["fixed_pls"]]
            else:
                row = fit_candidate(spec, p["train"], p["validation"], p["feature_sets"][spec.feature_set], 42)
                results[spec.id] = [row]
        search = feature_trial_specs(p["feature_sets"]) + model_trial_specs(p["feature_sets"])
        search = enforce_budget(search, budget)
        start = time.perf_counter(); skipped = []
        for spec in search:
            seeds = cfg.get("seeds", [42, 43, 44]) if spec.model in ("extra_trees", "hist_gradient") else [42]
            for seed in seeds:
                if time.perf_counter() - start > budget.max_seconds:
                    skipped.append({"candidate": spec.id, "seed": seed, "reason": "time_budget_exhausted"})
                    continue
                row = fit_candidate(spec, p["train"], p["validation"], p["feature_sets"][spec.feature_set], int(seed))
                results.setdefault(spec.id, []).append(row)
        strategies = strategy_candidates(p["feature_sets"])
        fixed_ids = [s.id for s in fixed_specs()]
        fixed_best_id = min(fixed_ids, key=lambda x: (results[x][0]["validation"]["rmse"], x))
        hypotheses_groups = {g for h in p["hypotheses"] for g in h.get("feature_groups", [])}
        strategies["agent"] = [x for x in strategies["agent"] if not (x == "model_label_history_extra_trees" and "label_history" not in hypotheses_groups) and not (x == "model_sensor_lag_extra_trees" and "sensor_lag" not in hypotheses_groups)]
        selections = {}
        margin = float(cfg.get("gate", {}).get("min_validation_improvement", .005))
        for name, ids in strategies.items():
            selections[name] = _select(ids, results, fixed_best_id, margin)
        feature_ids = [s.id for s in feature_trial_specs(p["feature_sets"])]
        feature_winner = _select(feature_ids, results, "feature_base_ridge10", 0.0)
        return {"results": results, "selections": selections, "feature_winner": feature_winner, "fixed_best_id": fixed_best_id, "search_budget": {"max_model_trials": budget.max_model_trials, "planned": len(search), "executed": len([k for k in results if k not in {s.id for s in fixed_specs()}]), "fit_runs": sum(len(v) for k, v in results.items() if k not in {s.id for s in fixed_specs()}), "skipped": skipped, "elapsed_seconds": time.perf_counter() - start}}

    def capability_role(p):
        selection = p["selections"]["agent"]
        representative = selection["selected_rows"][0]
        asset = build_asset(p["lag"], p["contract"], representative, representative["feature_names"], p["registry"], p["process_knowledge"], budget.to_dict()).to_dict()
        asset["strategy"]["fallback"] = p["fixed_best_id"]
        asset["strategy"]["historical_reference"] = "fixed_pls"
        return {"asset": asset}

    def validator_role(p):
        baseline = p["results"][p["fixed_best_id"]][0]
        agent = p["selections"]["agent"]["selected_rows"][0]
        gate = independent_gate(agent, baseline, cfg.get("gate", {}))
        selected_ids = {"fixed_persistence", "fixed_ridge", "fixed_pls", "fixed_rf", p["feature_winner"]["selected_id"]}
        selected_ids.update(s["selected_id"] for s in p["selections"].values())
        test_rows = []; predictions = []
        if not dev_only:
            for candidate_id in sorted(selected_ids):
                for row in p["results"].get(candidate_id, []):
                    pred = predict_flat(row["model"], p["test"][row["feature_names"]])
                    test_metrics = metrics(p["test"].target.to_numpy(), pred)
                    row["test"] = test_metrics
                    test_rows.append({"candidate_id": candidate_id, "seed": row["seed"], "feature_set": row["spec"]["feature_set"], "model": row["spec"]["model"], **test_metrics})
                    predictions.append(pd.DataFrame({"release_lag_minutes": p["lag"], "candidate_id": candidate_id, "seed": row["seed"], "target_time": p["test"].target_time.to_numpy(), "origin_time": p["test"].origin_time.to_numpy(), "y_true": p["test"].target.to_numpy(), "y_pred": pred}))
        p["asset"]["strategy"]["gate"] = gate
        if not dev_only:
            p["asset"]["evidence"]["test"] = _mean_metric(p["selections"]["agent"]["selected_rows"], "test", "rmse")
        return {"gate": gate, "test_rows": test_rows, "predictions": pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame(), "selection_locked_before_test": True, "test_evaluated": not dev_only}

    return {"data_intelligence": data_intelligence, "predictability": predictability, "process_knowledge": process_role, "feature_discovery": feature_role, "model_architect": model_role, "capability": capability_role, "independent_validator": validator_role}


def _safe_results(results: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows = []
    for candidate_id, group in results.items():
        for row in group:
            rows.append({"candidate_id": candidate_id, "seed": row["seed"], "feature_set": row["spec"]["feature_set"], "model": row["spec"]["model"], "strategy": row["spec"]["strategy"], "feature_count": row["feature_count"], "fit_seconds": row["fit_seconds"], **{f"validation_{k}": v for k, v in row["validation"].items()}, **{f"test_{k}": v for k, v in row.get("test", {}).items()}})
    return rows


def run_real(data_root: Path, cfg: dict[str, Any], output: Path, backend: str = "auto", llm_client=None, dev_only: bool = False) -> dict[str, Any]:
    bundle = load_mendeley(data_root)
    data_hash = sha256(bundle.raw_files["first"])
    lags = [int(x) for x in cfg.get("release_lags", [0, 120])]
    base_results = {lag: build_mendeley_features(bundle, horizon_minutes=60, sensor_delay_minutes=0, label_release_lag_minutes=lag, history_window_hours=6, min_sensor_rows=6, min_released_labels=3) for lag in lags}
    common = set.intersection(*(set(item.frame.target_time) for item in base_results.values()))
    budget = Budget(**cfg.get("budget", {}))
    planner = LLMHypothesisPlanner(llm_client) if llm_client is not None else RuleHypothesisPlanner()
    summary_rows = []; all_candidates = []; all_tests = []; all_predictions = []; assets = []; diagnostics = []; traces = []; feature_sets_out = {}; feature_registry = None
    for lag in lags:
        base = base_results[lag]
        dynamic = build_dynamic_features(bundle, base, cfg.get("feature", {}))
        frame = pd.concat([base.frame, dynamic], axis=1)
        frame = frame[frame.target_time.isin(common)].sort_values("target_time").reset_index(drop=True)
        split_cfg = cfg.get("split", {"train": .70, "validation": .15, "test": .15, "purge_minutes": 0})
        split = chronological_split(frame, train_fraction=split_cfg["train"], validation_fraction=split_cfg["validation"], test_fraction=split_cfg["test"], purge_minutes=split_cfg.get("purge_minutes", 0))
        frame = split.frame
        train = frame[frame.split == "train"].copy(); validation = frame[frame.split == "validation"].copy(); test = frame[frame.split == "test"].copy()
        payload = {"lag": lag, "train": train, "validation": validation, "test": test, "base_names": base.feature_names, "dynamic_names": list(dynamic.columns), "split_summary": split.summary, "common_targets": len(common), "data_sha256": data_hash, "bundle": bundle}
        workflow = DiscoveryWorkflow(_roles(cfg, planner, budget, dev_only), backend=backend, order=("data_intelligence", "predictability", "process_knowledge", "feature_discovery", "model_architect", "capability", "independent_validator"))
        state = workflow.run(payload)
        if state.get("error"):
            raise RuntimeError(f"2.0 workflow failed at {state['error']['node']}: {state['error']['message']}")
        feature_registry = state["registry"]
        feature_sets_out[str(lag)] = state["feature_sets"]
        diagnostics.append({"release_lag_minutes": lag, **state["diagnosis"]})
        traces.extend([{ "release_lag_minutes": lag, **item} for item in state["trace"]])
        for candidate in _safe_results(state["results"]):
            all_candidates.append({"release_lag_minutes": lag, **candidate})
        for test_row in state["test_rows"]:
            all_tests.append({"release_lag_minutes": lag, **test_row})
        if not state["predictions"].empty:
            all_predictions.append(state["predictions"])
        selection_summaries = {name: _selection_summary(selection) for name, selection in state["selections"].items()}
        for name, selection in state["selections"].items():
            selected_rows = selection["selected_rows"]
            selection_summaries[name]["test_rmse"] = _mean_metric(selected_rows, "test", "rmse") if not dev_only else None
            selection_summaries[name]["test_r2"] = _mean_metric(selected_rows, "test", "r2") if not dev_only else None
        feature_summary = _selection_summary(state["feature_winner"])
        feature_summary["test_rmse"] = _mean_metric(state["feature_winner"]["selected_rows"], "test", "rmse") if not dev_only else None
        baseline_test = _mean_metric(state["results"]["fixed_pls"], "test", "rmse") if not dev_only else None
        strongest_test = _mean_metric(state["results"][state["fixed_best_id"]], "test", "rmse") if not dev_only else None
        for name, summary in selection_summaries.items():
            if summary.get("test_rmse") and baseline_test and summary["test_rmse"]["mean"] is not None and baseline_test["mean"] is not None:
                summary["test_delta_vs_fixed_pls"] = summary["test_rmse"]["mean"] - baseline_test["mean"]
            if summary.get("test_rmse") and strongest_test and summary["test_rmse"]["mean"] is not None and strongest_test["mean"] is not None:
                summary["test_delta_vs_strongest_fixed"] = summary["test_rmse"]["mean"] - strongest_test["mean"]
        agent_rows = state["selections"]["agent"]["selected_rows"]
        representative = agent_rows[0]
        artifact_dir = output / "artifacts" / f"lag_{lag}"; artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact = artifact_dir / "agent_selected.joblib"
        joblib.dump({"model": representative["model"], "feature_names": representative["feature_names"], "spec": representative["spec"], "seed": representative["seed"]}, artifact)
        state["asset"]["model"]["artifact"] = {"path": str(artifact.relative_to(output)), "sha256": sha256(artifact)}
        if representative["spec"]["id"] != "fixed_pls":
            baseline_artifact = artifact_dir / "fixed_pls.joblib"
            joblib.dump({"model": state["results"]["fixed_pls"][0]["model"], "feature_names": state["results"]["fixed_pls"][0]["feature_names"], "spec": state["results"]["fixed_pls"][0]["spec"], "seed": 42}, baseline_artifact)
        assets.append(state["asset"])
        summary_rows.append({"release_lag_minutes": lag, "backend": state["backend"], "contract": state["contract"], "feature_winner": feature_summary, "strategies": selection_summaries, "gate": state["gate"], "fixed_best_id": state["fixed_best_id"], "search_budget": state["search_budget"], "test_evaluated": state["test_evaluated"], "selection_locked_before_test": state["selection_locked_before_test"]})
    return {"rows": summary_rows, "candidates": all_candidates, "test": all_tests, "predictions": pd.concat(all_predictions, ignore_index=True) if all_predictions else pd.DataFrame(), "assets": assets, "diagnostics": diagnostics, "trace": traces, "feature_sets": feature_sets_out, "feature_registry": feature_registry, "data_sha256": data_hash, "llm_calls": getattr(planner, "calls", []), "backend_requested": backend, "dev_only": dev_only}


def run_suite(data_root: Path, output: Path, suite: str = "all", backend: str = "auto", llm_client=None, dev_only: bool = False) -> dict[str, Any]:
    if suite not in ("all", "real", "synthetic"):
        raise ValueError("suite must be all, real or synthetic")
    cfg = load_yaml("discovery.yaml")["discovery"]
    output.mkdir(parents=True, exist_ok=True)
    real = run_real(data_root, cfg, output, backend, llm_client, dev_only) if suite in ("all", "real") else None
    synthetic = run_synthetic(cfg) if suite in ("all", "synthetic") else None
    plan = (PROJECT_ROOT / cfg["plan_file"]).resolve()
    manifest = {"run_id": utc_now(), "research_version": cfg["version"], "suite": suite, "backend": backend, "dev_only": dev_only, "data_root": str(data_root), "plan": {"path": str(plan), "sha256": sha256(plan) if plan.exists() else None}, "config_sha256": sha256(PROJECT_ROOT / "configs" / "discovery.yaml"), "source_hashes": source_hashes(PROJECT_ROOT), "environment": environment(), "selection_protocol": "train fit; validation-only feature/model selection; final test evaluated once per frozen candidate/seed; no test-driven iteration", "historical_reports_overwritten": False}
    result = {"manifest": manifest, "real": real, "synthetic": synthetic, "config": cfg}
    write_json(output / "manifest.json", manifest)
    write_json(output / "results.json", {"manifest": manifest, "real": {k: v for k, v in real.items() if k != "predictions"} if real else None, "synthetic": synthetic, "config": cfg})
    if real:
        pd.DataFrame(real["candidates"]).to_csv(output / "candidates.csv", index=False)
        pd.DataFrame(real["test"]).to_csv(output / "test_metrics.csv", index=False)
        if not real["predictions"].empty:
            real["predictions"].to_csv(output / "test_predictions.csv.gz", index=False, compression="gzip")
        write_json(output / "diagnostics.json", real["diagnostics"])
        write_json(output / "feature_registry.json", real["feature_registry"])
        write_json(output / "feature_sets.json", real["feature_sets"])
        write_json(output / "capability_assets.json", real["assets"])
        (output / "trace.jsonl").write_text("\n".join(json.dumps(row, ensure_ascii=False, default=str) for row in real["trace"]) + "\n", encoding="utf-8")
    if synthetic:
        write_json(output / "simulation_results.json", synthetic)
    return result
