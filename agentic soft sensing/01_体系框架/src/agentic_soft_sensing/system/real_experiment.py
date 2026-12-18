import hashlib
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..adaptation.missingness import Scenario as MissingScenario, apply_mask, generate_mask, mask_digest
from ..config import load_yaml, project_config
from ..data.features import build_mendeley_features
from ..data.loaders import load_mendeley
from ..intelligence.diagnosis import inject_events
from ..lifecycle.events import inject_lifecycle_events, propagate_label_history
from ..provenance import sha256, write_json
from .contracts import DomainContract, Scenario
from .readiness import current_external_readiness
from .real_data import RealData, split_real_frame
from .real_tools import RealResources, RealTools
from .workflow import SystemWorkflow


ALGORITHMS = {"E2": ["transfer.strategies.make_context", "transfer.strategies.agent_selection", "transfer.strategies.fit_scratch", "transfer.strategies.fit_fine_tune", "transfer.strategies.predict_strategy"], "E3": ["adaptation.strategies.training_importance", "adaptation.strategies.GroupImputers", "adaptation.strategies.SubsetBank", "adaptation.planner.calibrate_policy", "adaptation.planner.adaptive_actions", "adaptation.planner.risk_scores"], "E4": ["intelligence.diagnosis.causal_residual_signal", "intelligence.diagnosis.fit_diagnosis_stats", "intelligence.diagnosis.input_signals", "intelligence.diagnosis.diagnose", "intelligence.uncertainty.calibrate_uncertainty"], "E5": ["lifecycle.strategies.fit_candidate", "lifecycle.strategies.shadow_metrics", "lifecycle.strategies.input_quality", "lifecycle.strategies.release_ends", "lifecycle.strategies.safe_array", "lifecycle.admission.AdmissionGate", "lifecycle.manager.LifecycleManager"]}


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    converted = [{key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value for key, value in row.items()} for row in rows]
    pd.DataFrame(converted).to_csv(path, index=False)


def _domain(cfg: dict[str, Any], feature_names: list[str], units: dict[str, Any], horizon: int) -> DomainContract:
    feature_units = {name: units.get(name) for name in feature_names}
    semantics = {}
    for name in feature_names:
        if name.startswith("latest__"): semantics[name] = f"mendeley_latest_process:{name.split('__', 1)[1]}"
        elif name.startswith("mean6h__"): semantics[name] = f"mendeley_mean6h_process:{name.split('__', 1)[1]}"
        elif name in ("last_si", "si_mean_3"): semantics[name] = "released_hot_metal_silicon"
        elif name == "si_age_minutes": semantics[name] = "elapsed_since_last_released_si"
        elif name == "released_label_count_24h": semantics[name] = "released_si_count_last_24h"
        elif name == "sensor_age_minutes": semantics[name] = "elapsed_since_latest_sensor_row"
    return DomainContract(cfg["dataset_id"], cfg["process"], cfg["asset_id"], cfg["target"], cfg["target_unit"], horizon, tuple(feature_names), feature_units, semantics, ("last_si", "si_mean_3"), tuple(cfg["physical_bounds"]), cfg["evidence_kind"], cfg["feature_set_id"], cfg["model_id"])


def _assign_X(frame: pd.DataFrame, X: pd.DataFrame, feature_names: list[str]) -> None:
    frame.loc[:, feature_names] = X[feature_names].to_numpy()


def _propagate(history: pd.DataFrame, frame: pd.DataFrame, feature_names: list[str], lag: int) -> None:
    X = propagate_label_history(history, frame, frame[feature_names], frame.target.to_numpy(), lag)
    _assign_X(frame, X, feature_names)


def _event_ids(frame: pd.DataFrame, events: list[dict[str, Any]]) -> np.ndarray:
    ids = np.full(len(frame), -1, dtype=int)
    for event in events:
        if "start" in event and "end" in event:
            ids[event["start"]:event["end"]] = int(event.get("event_id", -1))
    return ids


def _scenario_data(base: dict[str, pd.DataFrame], feature_names: list[str], lag: int, spec: dict[str, Any], seed: int, resources: RealResources, e3: dict[str, Any], e4: dict[str, Any], e5: dict[str, Any], real_cfg: dict[str, Any]) -> RealData:
    frames = {name: frame.copy().reset_index(drop=True) for name, frame in base.items()}
    truth = {name: np.full(len(frame), "normal", dtype=object) for name, frame in frames.items()}
    events: dict[str, list[dict[str, Any]]] = {name: [] for name in frames}
    scenario_id = spec["id"]
    if scenario_id == "controlled_missing":
        missing = MissingScenario(spec["missing"], float(spec["missing_ratio"]), seed)
        for split_code, name in ((2, "shadow"), (3, "test")):
            frame = frames[name]; mask = generate_mask(frame.target_time, resources.groups, missing, e3, resources.importance["order"], split_code)
            X = apply_mask(frame, feature_names, resources.groups, mask); _assign_X(frame, X, feature_names)
            truth[name][mask.any(axis=1)] = "missing"
            events[name].append({"type": "controlled_missing", "mechanism": missing.mechanism, "ratio": missing.ratio, "seed": seed, "split_code": split_code, "mask_sha256": mask_digest(mask), "rows_with_missing": int(mask.any(axis=1).sum())})
    elif scenario_id == "controlled_stress":
        if spec.get("validation_covariate_shift"):
            validation_cfg = {**e4, "diagnosis_event_types": ["covariate_shift"], "diagnosis_start_fractions": [real_cfg["controlled_validation"]["start_fraction"]], "diagnosis_event_length_rows": real_cfg["controlled_validation"]["event_length_rows"], "diagnosis_start_jitter_rows": real_cfg["controlled_validation"]["start_jitter_rows"]}
            frame = frames["validation"]; injected = inject_events(frame, feature_names, resources.groups, resources.importance["order"], resources.stats, validation_cfg, seed, 1)
            _assign_X(frame, injected["X"], feature_names); frame["target"] = injected["y"]; truth["validation"] = injected["truth"]; events["validation"] = injected["events"]
        if spec.get("lifecycle_events"):
            for split_code, name in ((2, "shadow"), (3, "test")):
                frame = frames[name]; injected = inject_lifecycle_events(frame, feature_names, resources.groups, resources.importance["order"], resources.stats, e5, seed + split_code)
                _assign_X(frame, injected["X"], feature_names); frame["target"] = injected["y"]; truth[name] = injected["truth"]; events[name] = injected["events"]
                if e5.get("propagate_label_history", True):
                    history = pd.concat([frames[split] for split in ("train", "validation") + (("shadow",) if name == "test" else ())], ignore_index=True)
                    _propagate(history, frame, feature_names, lag)
    elif scenario_id == "controlled_recoverable_shift":
        shift = float(spec["target_shift"]); start = int(len(frames["validation"]) * float(spec["validation_shift_start_fraction"]))
        frame = frames["validation"]; frame.loc[start:, "target"] = np.clip(frame.loc[start:, "target"].to_numpy() + shift, e5["physical_min"], e5["physical_max"]); truth["validation"][start:] = "target_shift"
        events["validation"].append({"event_id": 0, "type": "target_shift", "start": start, "end": len(frame), "start_time": str(frame.target_time.iloc[start]), "end_time": str(frame.target_time.iloc[-1]), "shift": shift})
        _propagate(frames["train"], frame, feature_names, lag)
        frame = frames["shadow"]; frame["target"] = np.clip(frame.target.to_numpy() + shift, e5["physical_min"], e5["physical_max"]); truth["shadow"][:] = "target_shift"
        events["shadow"].append({"event_id": 0, "type": "target_shift", "start": 0, "end": len(frame), "start_time": str(frame.target_time.iloc[0]), "end_time": str(frame.target_time.iloc[-1]), "shift": shift})
        _propagate(pd.concat([frames["train"], frames["validation"]], ignore_index=True), frame, feature_names, lag)
        _propagate(pd.concat([frames["train"], frames["validation"], frames["shadow"]], ignore_index=True), frames["test"], feature_names, lag)
        events["test"].append({"event_id": 0, "type": "reversion", "start": 0, "end": len(frames["test"]), "start_time": str(frames["test"].target_time.iloc[0]), "end_time": str(frames["test"].target_time.iloc[-1]), "shift": 0.0})
    return RealData(frames, feature_names, lag, bool(spec.get("shadow_labels_available", True)), truth, events)


def _summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups = defaultdict(list)
    for row in rows: groups[(row["release_lag_minutes"], row["scenario"])].append(row)
    output = []
    for (lag, scenario), items in sorted(groups.items()):
        item = {"release_lag_minutes": lag, "scenario": scenario, "n_runs": len(items), "action_counts": {action: sum(row["action"] == action for row in items) for action in sorted({row["action"] for row in items})}, "gate_rejections": sum(any(role["role"] == "evaluation" and role["action"] == "reject" for role in row["roles"]) for row in items), "rollbacks": sum(row["action"] == "rollback" for row in items), "mean_tool_calls": float(np.mean([row["tool_call_count"] for row in items]))}
        for field in ("stable_rmse", "paired_stable_rmse", "final_rmse", "prediction_availability", "test_interval_coverage", "test_unsafe_rate", "elapsed_seconds"):
            values = [row[field] for row in items if row.get(field) is not None]
            item[f"mean_{field}"] = float(np.mean(values)) if values else None
        output.append(item)
    return output


def run_p3_real(data_root: Path, output_dir: Path, trace=None, workflow_factory=None, workflow_info=None) -> dict[str, Any]:
    started = time.perf_counter(); cfg = load_yaml("p3_real.yaml")["p3_real"]; forecast = project_config()["forecast"]
    e2 = load_yaml("phase2.yaml")["phase2"]; e3 = load_yaml("phase3.yaml")["phase3"]; e4 = load_yaml("phase4.yaml")["phase4"]; e5 = load_yaml("phase5.yaml")["phase5"]
    bundle = load_mendeley(data_root); feature_results = {}
    for lag in cfg["release_lags_minutes"]:
        feature_results[lag] = build_mendeley_features(bundle, horizon_minutes=forecast["horizon_minutes"], sensor_delay_minutes=forecast["sensor_delay_minutes"], label_release_lag_minutes=lag, history_window_hours=forecast["history_window_hours"], min_sensor_rows=forecast["min_sensor_rows"], min_released_labels=forecast["min_released_labels"])
    common = set.intersection(*(set(item.frame.target_time) for item in feature_results.values()))
    rows = []; prediction_frames = []; resources_summary = {}; splits = {}; feature_hashes = {}; domain = None
    for lag in cfg["release_lags_minutes"]:
        features = feature_results[lag]; aligned = features.frame[features.frame.target_time.isin(common)].reset_index(drop=True)
        feature_hashes[str(lag)] = hashlib.sha256(pd.util.hash_pandas_object(aligned, index=False).values.tobytes()).hexdigest()
        base = split_real_frame(aligned, cfg["split"]); splits[str(lag)] = RealData(base, features.feature_names, lag).summary()
        domain = _domain(cfg, features.feature_names, features.feature_units, forecast["horizon_minutes"])
        resources = RealResources(base["train"], base["validation"], features.feature_names, lag, e2, e3, e4, cfg["calibration_scenarios"])
        resources_summary[str(lag)] = resources.summary()
        if trace: trace.event("p3_real_lag", "setup_completed", release_lag_minutes=lag, rows=len(aligned), setup_seconds=resources.setup_seconds)
        for spec in cfg["scenarios"]:
            for seed in spec["seeds"]:
                scenario = Scenario.from_config(spec); data = _scenario_data(base, features.feature_names, lag, spec, seed, resources, e3, e4, e5, cfg)
                policy = {**e5, "physical_min": domain.physical_bounds[0], "physical_max": domain.physical_bounds[1], "require_interval_coverage": True}
                tools = RealTools(domain, scenario, data, policy, resources, {"e2": e2, "e3": e3, "e4": e4, "e5": e5, "real": cfg}, seed)
                workflow = workflow_factory() if workflow_factory is not None else SystemWorkflow()
                row = workflow.run(domain, scenario, data, policy, "coordinated", tools)
                test_evidence = tools.test_evidence(); widths = tools.uncertainty_widths(data.test_X)
                final = np.asarray(row["test_predictions"], dtype=float); stable = np.asarray(row["stable_test_predictions"], dtype=float); finite = np.isfinite(final); stable_finite = np.isfinite(stable)
                row.update({"release_lag_minutes": lag, "seed": seed, "test_interval_coverage": float((np.abs(data.test_y[finite] - final[finite]) <= widths[finite]).mean()) if finite.any() else None, "stable_interval_coverage": float((np.abs(data.test_y[stable_finite] - stable[stable_finite]) <= widths[stable_finite]).mean()) if stable_finite.any() else None, "test_unsafe_rate": float((np.abs(data.test_y[finite] - final[finite]) > e5["error_tolerance"]).mean()) if finite.any() else None, "e3_test": {"mask_sha256": test_evidence["mask_sha256"], "action_counts": test_evidence["action_counts"], "rejected_rows": int((~test_evidence["accepted"]).sum())}, "controlled_events": data.events})
                candidate = tools._predict(tools.candidate, data.test_X) if tools.candidate is not None else np.full(len(final), np.nan)
                predictions = pd.DataFrame({"release_lag_minutes": lag, "scenario": scenario.scenario_id, "seed": seed, "target_time": data.frames["test"].target_time, "origin_time": data.frames["test"].origin_time, "y_true": data.test_y, "stable_prediction": stable, "final_prediction": final, "candidate_prediction": candidate, "interval_width": widths, "interval_lower": final - widths, "interval_upper": final + widths, "version": row["test_versions"], "e3_action": test_evidence["actions"], "e3_risk": test_evidence["risk"], "e3_accepted": test_evidence["accepted"], "truth": data.truth["test"], "event_id": _event_ids(data.frames["test"], data.events["test"])})
                prediction_frames.append(predictions)
                for key in ("test_predictions", "stable_test_predictions", "test_versions"):
                    row.pop(key, None)
                rows.append(row)
                if trace: trace.event("p3_real_scenario", "completed", release_lag_minutes=lag, scenario=scenario.scenario_id, seed=seed, action=row["action"], gate_reasons=row["gate_reasons"], final_rmse=row["final_rmse"], tool_calls=row["tool_call_count"], operator_calls=row["tool_calls"])
    external = current_external_readiness(data_root, 1000, 3)
    if domain is None:
        raise ValueError("Real experiment requires at least one label-release lag")
    schema = {"feature_names": list(domain.feature_names), "feature_units": dict(domain.feature_units), "unknown_feature_units": [name for name in domain.feature_names if name in domain.feature_units and domain.feature_units[name] is None], "require_feature_units": True, "require_feature_semantics": True, "unit_source": "Mendeley official attribute dictionary; R numeric unit/basis is not explicitly specified"}
    result = {"phase": cfg["phase"], "evidence_kind": cfg["evidence_kind"], "dataset": cfg["dataset_id"], "asset_id": cfg["asset_id"], "process": cfg["process"], "config": cfg, "common_target_rows": len(common), "splits": splits, "feature_schema": schema, "feature_frame_sha256": feature_hashes, "data_sha256": {key: sha256(path) for key, path in bundle.raw_files.items()}, "algorithms": ALGORITHMS, "resources": resources_summary, "rows": rows, "summary": _summary(rows), "external_readiness": external, "cross_device_run": False, "cross_process_run": False, "elapsed_seconds": time.perf_counter() - started, "workflow": workflow_info or {"name": "legacy_SystemWorkflow", "literal_llm": False}, "notes": ["Single Mendeley asset with chronological train/validation/shadow/test splits; not cross-device or cross-process evidence.", "Controlled interventions are synthetic modifications of held-out real rows, not observed industrial failures.", "Validation labels are eligible only when released before the first shadow origin; shadow labels only when released before the first test origin; test labels are used only for causal chunk monitoring and final evaluation.", "0 and 120 minute label delays are explicit assumptions, not observed lab release timestamps.", "No ZJU data are trained or merged; external readiness remains fail-closed.", "All planners are deterministic; no literal LLM is configured or evaluated." if workflow_info is None else "Agentic workflow planning uses only a generic task template; industrial observations are never sent to the LLM."]}
    output_dir.mkdir(parents=True, exist_ok=True); write_json(output_dir / "p3_real_results.json", result)
    _csv(output_dir / "p3_real_detail.csv", rows); _csv(output_dir / "p3_real_summary.csv", result["summary"]); _csv(output_dir / "p3_real_external_checks.csv", external.get("checks", []))
    pd.concat(prediction_frames, ignore_index=True).to_csv(output_dir / "p3_real_predictions.csv.gz", index=False, compression="gzip", float_format="%.8f")
    return result
