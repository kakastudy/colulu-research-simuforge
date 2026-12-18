"""Controlled 2.0 experiments E1/E4–E8; never treated as industrial evidence."""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline

from ..evaluation.metrics import metrics
from .diagnosis import diagnose_synthetic
from .runtime import simulate_routing, simulate_runtime
from .simulation import SCENARIOS, simulate_known_truth, simulate_process
from .transfer import run_transfer_simulation
from .workflow import independent_gate


def _fit_predict(frame: pd.DataFrame, features: list[str]) -> dict[str, Any]:
    train = frame[frame.split == "train"].dropna(subset=["target"])
    val = frame[frame.split == "validation"].dropna(subset=["target"])
    test = frame[frame.split == "test"].dropna(subset=["target"])
    model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", Ridge(alpha=1.0))])
    model.fit(train[features], train.target)
    return {"validation": metrics(val.target.to_numpy(), model.predict(val[features])), "test": metrics(test.target.to_numpy(), model.predict(test[features])), "features": features}


def run_e1(seeds: list[int], n: int = 1400) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        for scenario in SCENARIOS:
            generated = simulate_known_truth(n=n, seed=seed, scenario=scenario)
            frame = generated["frame"]; available = generated["available_features"]
            dev = frame[frame.split.isin(["train", "validation"])].copy()
            diagnosis = diagnose_synthetic(dev, available, declared_lag=3)
            baseline = _fit_predict(frame, available)
            intervention_features = available.copy()
            if diagnosis["primary_cause"] == "lag_information_gap":
                intervention_features = list(dict.fromkeys([*available, "x_lag3", "x_lag6"]))
            elif diagnosis["primary_cause"] == "missing_sensor":
                frame = frame.copy(); frame["x_mean3"] = frame[["x_current", "x_lag1", "x_lag2"]].mean(axis=1)
                intervention_features = list(dict.fromkeys([*available, "x_mean3"]))
            elif diagnosis["primary_cause"] == "sensor_noise":
                frame = frame.copy(); frame["x_smooth3"] = frame[["x_current", "x_lag1", "x_lag2"]].mean(axis=1)
                intervention_features = list(dict.fromkeys([*available, "x_smooth3"]))
            intervention = _fit_predict(frame, intervention_features)
            truth = generated["truth"]["known_cause"]
            rows.append({"seed": seed, "scenario": scenario, "truth": truth, "predicted": diagnosis["primary_cause"], "correct": diagnosis["primary_cause"] == truth, "diagnosis": diagnosis, "baseline": baseline, "intervention": intervention, "intervention_applied": intervention_features != available})
    clean = [r for r in rows if r["truth"] == "none"]
    nonclean = [r for r in rows if r["truth"] != "none"]
    return {"rows": rows, "summary": {"accuracy": float(np.mean([r["correct"] for r in rows])), "cause_recall": float(np.mean([r["correct"] for r in nonclean])) if nonclean else None, "false_positive_rate": float(np.mean([r["predicted"] != "none" for r in clean])) if clean else None, "n": len(rows)}, "scope": "synthetic known truth; diagnosis sees no truth column"}


def run_e4(seeds: list[int], n: int = 1400) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        generated = simulate_process(n=n, seed=seed); frame = generated["frame"]
        raw = _fit_predict(frame, ["x1", "x2"])
        data_lag = _fit_predict(frame, ["x1_lag3", "x2_lag3", "x1_lag6", "x2_lag6"])
        process = _fit_predict(frame, ["relation_lag3", "relation_lag6"])
        test = frame[frame.split == "test"].dropna(subset=["target"])
        graybox = .65 * test.relation_lag3.to_numpy() + .20 * test.relation_lag6.to_numpy()
        rows.append({"seed": seed, "raw_current": raw, "data_lag": data_lag, "process_feature": process, "graybox_known_equation": {"test": metrics(test.target.to_numpy(), graybox), "known_equation": True}, "truth": generated["truth"]})
    return {"rows": rows, "scope": "synthetic known relation; graybox is an oracle reference, not industrial mechanism validation"}


def run_e8(seeds: list[int], n: int = 1400) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        generated = simulate_known_truth(n=n, seed=seed, scenario="lag_hidden"); frame = generated["frame"]
        dev = frame[frame.split.isin(["train", "validation"])]
        diagnosis = diagnose_synthetic(dev, generated["available_features"])
        raw = _fit_predict(frame, ["x_current"])
        fixed = _fit_predict(frame, ["x_current", "x_lag3", "x_lag6"])
        full = fixed if diagnosis["primary_cause"] == "lag_information_gap" else raw
        bad = {"validation": {"rmse": .01}, "validation_predictions": np.full(100, 6.0)}
        gate = independent_gate(bad, {"validation": {"rmse": .2}}, {"min_rows": 100, "physical_min": 0, "physical_max": 5})
        process_frame = simulate_process(n=n, seed=seed)["frame"]
        no_process = _fit_predict(process_frame, ["x1_lag3", "x2_lag3", "x1_lag6", "x2_lag6"])
        with_process = _fit_predict(process_frame, ["relation_lag3", "relation_lag6"])
        transfer = run_transfer_simulation(seed)
        no_planning = {"test": transfer["metrics"]["shift_direct"], "action": "direct_transfer"}
        with_planning = {"test": transfer["metrics"]["shift_adapted"], "action": "model_adaptation"}
        rows.append({"seed": seed, "diagnosis": diagnosis, "A0_full_agent": full, "A1_no_diagnosis": raw, "A2_no_feature_discovery": raw, "A3_no_model_search": fixed, "A4_no_process_knowledge": no_process, "A4_full_process_knowledge": with_process, "A5_no_validator_sandbox": {"unsafe_action_rate": float(np.mean((bad["validation_predictions"] < 0) | (bad["validation_predictions"] > 5))), "gate_bypassed": True, "full_gate_decision": gate["decision"], "full_gate_reasons": gate["reasons"], "deployment_allowed": False}, "A6_no_transfer_planning": no_planning, "A6_full_transfer_planning": with_planning, "A8_fixed_rules": fixed, "A9_no_agent": raw, "scope": "synthetic; A4 uses a separate known-equation scenario; A6 uses controlled target offset; A5 is a sandbox safety counterexample"})
    return {"rows": rows, "scope": "controlled ablation; fixed rules may tie the deterministic agent; no LLM or industrial gain claim"}


def run_synthetic(cfg: dict[str, Any]) -> dict[str, Any]:
    seeds = [int(x) for x in cfg.get("simulation", {}).get("seeds", [42, 43, 44])]
    n = int(cfg.get("simulation", {}).get("rows", 1400))
    e1 = run_e1(seeds, n)
    e4 = run_e4(seeds, n)
    e6 = [run_transfer_simulation(seed) for seed in seeds]
    runtime = [simulate_runtime(n=900, seed=seed, label_delay=3) for seed in seeds]
    routing = [simulate_routing(n=1200, seed=seed) for seed in seeds]
    e8 = run_e8(seeds, n)
    return {"E1": e1, "E4": e4, "E5_E7": runtime, "E5_routing": routing, "E6": e6, "E8": e8, "seeds": seeds, "scope": "synthetic/controlled only; no cross-device, field, or LLM claim"}
