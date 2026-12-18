"""Extended 2.0 E1–E8 controlled comparisons and ablations.

These experiments are synthetic/controlled only. They never access the industrial
outer test and never claim field, cross-device or LLM gains.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear
from sklearn.impute import KNNImputer, SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..evaluation.metrics import metrics
from ..transfer.strategies import fit_fine_tune, fit_scratch, make_context, predict_strategy
from .automl import fit_automl
from .contracts import CapabilityAsset, TRANSFER_ORDER, TransferContract
from .diagnosis import diagnose_rule, diagnose_statistical, diagnose_synthetic
from .reliability import calibration_radius, interval_coverage
from .runtime import simulate_routing
from .simulation import SCENARIOS, simulate_known_truth
from .synthetic_experiments import run_e1, run_e4, run_e8
from .transfer import transfer_decision


def _rmse(y, pred) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(pred)) ** 2)))


def _summary(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    selected = [r for r in rows if r["method"] == method]
    clean = [r for r in selected if r["truth"] == "none"]
    nonclean = [r for r in selected if r["truth"] != "none"]
    return {
        "accuracy": float(np.mean([r["correct"] for r in selected])),
        "cause_recall": float(np.mean([r["correct"] for r in nonclean])) if nonclean else None,
        "false_positive_rate": float(np.mean([r["predicted"] != "none" for r in clean])) if clean else None,
        "n": len(selected),
    }


def run_e1_matrix(seeds: list[int], n: int = 1400) -> dict[str, Any]:
    base = run_e1(seeds, n)
    rows = []
    for seed in seeds:
        for scenario in SCENARIOS:
            generated = simulate_known_truth(n=n, seed=seed, scenario=scenario)
            frame = generated["frame"]
            dev = frame[frame.split.isin(["train", "validation"])]
            truth = generated["truth"]["known_cause"]
            for method, fn in (("agent_hybrid", diagnose_synthetic), ("fixed_rules", diagnose_rule), ("statistical", diagnose_statistical)):
                result = fn(dev, generated["available_features"])
                rows.append({"seed": seed, "scenario": scenario, "method": method, "truth": truth, "predicted": result["primary_cause"], "correct": result["primary_cause"] == truth, "diagnosis": result})
    return {"rows": rows, "summary": {m: _summary(rows, m) for m in ("agent_hybrid", "fixed_rules", "statistical")}, "interventions": base, "scope": "known-truth synthetic; fixed rules, statistical diagnosis and hybrid Agent are compared; truth is evaluation-only"}


def _process_frame(n: int, seed: int) -> tuple[pd.DataFrame, dict[str, Any]]:
    rng = np.random.default_rng(seed)
    def ar(rho):
        x = np.zeros(n)
        for i in range(1, n):
            x[i] = rho * x[i - 1] + rng.normal(0, .6)
        return x
    x1, x2 = ar(.78), ar(.72)
    relation = x1 + x2
    lag3 = np.r_[np.full(3, np.nan), relation[:-3]]
    lag6 = np.r_[np.full(6, np.nan), relation[:-6]]
    regime = (np.arange(n) // 200) % 2
    c3 = np.where(regime == 0, .65, .45)
    c6 = np.where(regime == 0, .20, .35)
    noise = rng.normal(0, .08, n)
    y = c3 * lag3 + c6 * lag6 + noise
    frame = pd.DataFrame({"target_time": pd.date_range("2020-01-01", periods=n, freq="h"), "target": y, "x1": x1, "x2": x2, "x1_lag3": np.r_[np.full(3, np.nan), x1[:-3]], "x2_lag3": np.r_[np.full(3, np.nan), x2[:-3]], "x1_lag6": np.r_[np.full(6, np.nan), x1[:-6]], "x2_lag6": np.r_[np.full(6, np.nan), x2[:-6]], "relation_lag3": lag3, "relation_lag6": lag6, "regime": regime, "oracle": c3 * lag3 + c6 * lag6})
    frame["split"] = "train"; frame.loc[int(n * .60):int(n * .80) - 1, "split"] = "validation"; frame.loc[int(n * .80):, "split"] = "test"
    return frame, {"relation": "x1+x2", "regime_0": "0.65*lag3+0.20*lag6", "regime_1": "0.45*lag3+0.35*lag6", "constraint": "nonnegative lag coefficients; intercept unrestricted"}


def _fit_ridge(frame: pd.DataFrame, features: list[str]) -> tuple[Pipeline, dict[str, Any], dict[str, Any]]:
    train = frame[frame.split == "train"].dropna(subset=["target"])
    val = frame[frame.split == "validation"].dropna(subset=["target"])
    test = frame[frame.split == "test"].dropna(subset=["target"])
    model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", Ridge(alpha=1.0))])
    model.fit(train[features], train.target)
    return model, metrics(val.target.to_numpy(), model.predict(val[features])), metrics(test.target.to_numpy(), model.predict(test[features]))


def _constrained(frame: pd.DataFrame) -> tuple[np.ndarray, dict[str, Any], dict[str, Any]]:
    train = frame[frame.split == "train"].dropna(subset=["target", "relation_lag3", "relation_lag6"])
    val = frame[frame.split == "validation"].dropna(subset=["target", "relation_lag3", "relation_lag6"])
    test = frame[frame.split == "test"].dropna(subset=["target", "relation_lag3", "relation_lag6"])
    def design(part):
        return np.column_stack([np.ones(len(part)), part.relation_lag3, part.relation_lag6])
    x = design(train); y = train.target.to_numpy(); penalty = np.diag([0.0, 1.0, 1.0])
    coef = lsq_linear(np.vstack([x, penalty]), np.r_[y, np.zeros(3)], bounds=([-np.inf, 0, 0], [np.inf, np.inf, np.inf])).x
    return coef, metrics(val.target.to_numpy(), design(val) @ coef), metrics(test.target.to_numpy(), design(test) @ coef)


def run_e4_matrix(seeds: list[int], n: int = 1400) -> dict[str, Any]:
    original = run_e4(seeds, n)
    rows = []
    for seed in seeds:
        frame, truth = _process_frame(n, seed)
        methods = {}
        for name, features in (("raw_current", ["x1", "x2"]), ("data_lag", ["x1_lag3", "x2_lag3", "x1_lag6", "x2_lag6"]), ("process_feature", ["relation_lag3", "relation_lag6"])):
            model, val, test = _fit_ridge(frame, features)
            methods[name] = {"validation": val, "test": test, "features": features, "model": model}
        coef, val, test = _constrained(frame)
        methods["constrained"] = {"validation": val, "test": test, "coefficients": coef.tolist(), "constraint_violation_rate": float(np.mean(coef[1:] < 0))}
        test_frame = frame[frame.split == "test"].dropna(subset=["target", "oracle"])
        methods["graybox_oracle"] = {"test": metrics(test_frame.target.to_numpy(), test_frame.oracle.to_numpy()), "known_equation": True}
        for name, item in methods.items():
            if name == "graybox_oracle":
                pred = test_frame.oracle.to_numpy()
            elif name == "constrained":
                pred = np.column_stack([np.ones(len(test_frame)), test_frame.relation_lag3, test_frame.relation_lag6]) @ coef
            else:
                pred = item["model"].predict(test_frame[item["features"]])
            item["regime_rmse"] = {str(r): _rmse(test_frame.loc[test_frame.regime == r, "target"], pred[test_frame.regime.to_numpy() == r]) for r in sorted(test_frame.regime.unique())}
            item.pop("model", None)
        rows.append({"seed": seed, "truth": truth, "methods": methods})
    return {"rows": rows, "original_reference": original, "scope": "synthetic known relation and known regime coefficients; constrained model is not industrial mechanism validation"}


EVENT_SCENARIOS = ("steady", "load_change", "phase_switch", "slow_drift", "abrupt_disturbance", "recovery")


def _event_frame(n: int, seed: int, scenario: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    if scenario not in EVENT_SCENARIOS:
        raise ValueError(scenario)
    rng = np.random.default_rng(seed); x = np.zeros(n)
    for i in range(1, n):
        x[i] = .82 * x[i - 1] + rng.normal(0, .5)
    lag = np.r_[np.full(3, np.nan), x[:-3]]; noise = rng.normal(0, .08, n)
    start, end = int(n * .55), int(n * .75); y = .75 * lag + noise; oracle = .75 * lag
    truth = np.zeros(n, dtype=bool)
    if scenario == "load_change":
        y[start:] += .6; oracle[start:] += .6; truth[start:] = True; end = n
    elif scenario == "phase_switch":
        y[start:] = 1.15 * lag[start:] + .3 + noise[start:]; oracle[start:] = 1.15 * lag[start:] + .3; truth[start:] = True; end = n
    elif scenario == "slow_drift":
        ramp = np.clip((np.arange(n) - start) / 150.0, 0, 1) * .8
        y += ramp; oracle += ramp; truth[start:] = True; end = n
    elif scenario == "abrupt_disturbance":
        y[start:end] += 1.1; oracle[start:end] += 1.1; truth[start:end] = True
    elif scenario == "recovery":
        y[start:end] += 1.1; oracle[start:end] += 1.1; truth[start:end] = True
        fade = np.linspace(1.1, 0, 80, endpoint=True); stop = min(end + 80, n)
        y[end:stop] += fade[:stop - end]; oracle[end:stop] += fade[:stop - end]
    frame = pd.DataFrame({"x": lag, "target": y, "oracle": oracle, "truth": truth})
    return frame, {"event_start": start if scenario != "steady" else None, "event_end": end if scenario != "steady" else None, "scenario": scenario}


def run_e5_matrix(seeds: list[int], n: int = 1200, label_delay: int = 3) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        for scenario in EVENT_SCENARIOS:
            frame, event = _event_frame(n, seed, scenario); train_end = int(n * .30)
            train = frame.iloc[10:train_end].dropna(); global_model = Ridge(alpha=1).fit(train[["x"]], train.target)
            global_pred = global_model.predict(frame[["x"]].fillna(0)); online = global_pred.copy(); retrain = global_pred.copy(); oracle = frame.oracle.to_numpy()
            model = global_model; rolling = deque(maxlen=12); detected = np.zeros(n, dtype=bool); recovered = np.zeros(n, dtype=bool); last_fit = -10**9; above = 0; below = 0
            for i in range(n):
                released = i - max(label_delay, 1)
                if released >= 0 and np.isfinite(frame.target.iloc[released]):
                    rolling.append(frame.target.iloc[released] - global_pred[released])
                signal = float(np.mean(rolling)) if rolling else 0.0
                if i >= train_end:
                    online[i] = global_pred[i] + .8 * signal
                    if len(rolling) >= 8 and abs(signal) > .35:
                        detected[i] = True; above += 1
                    else:
                        above = 0
                    if above >= 8 and i - last_fit >= 120 and released >= 180:
                        history = frame.iloc[max(0, released - 180):released + 1].dropna(subset=["x", "target"])
                        if len(history) >= 100:
                            model = Ridge(alpha=1).fit(history[["x"]], history.target); last_fit = i
                    retrain[i] = model.predict(frame.iloc[[i]][["x"]].fillna(0))[0]
                    if event["event_end"] is not None and i >= event["event_end"] and len(rolling) >= 8 and abs(signal) < .15:
                        below += 1
                    else:
                        below = 0
                    if below >= 8:
                        recovered[i] = True
            truth = frame.truth.to_numpy(); tp = int((truth & detected).sum()); fp = int((~truth & detected).sum()); fn = int((truth & ~detected).sum())
            precision = tp / (tp + fp) if tp + fp else 0.0; recall = tp / (tp + fn) if tp + fn else 0.0; f1 = 2 * precision * recall / (precision + recall) if precision + recall else (None if scenario == "steady" else 0.0)
            first = int(np.where(detected & truth)[0][0]) if np.any(detected & truth) else None
            recovery = int(np.where(recovered)[0][0]) if np.any(recovered) else None
            method_preds = {"global": global_pred, "S3_online_residual": online, "drift_retrain": retrain, "fixed_multimodel_oracle": oracle}
            methods = {}
            for name, pred in method_preds.items():
                phases = {"all": metrics(frame.target.iloc[train_end:].to_numpy(), pred[train_end:])}
                if event["event_start"] is not None:
                    s = event["event_start"]; e = event["event_end"]
                    phases["pre"] = metrics(frame.target.iloc[train_end:s].to_numpy(), pred[train_end:s])
                    if e > s:
                        phases["event"] = metrics(frame.target.iloc[s:e].to_numpy(), pred[s:e])
                    if e < n:
                        phases["post"] = metrics(frame.target.iloc[e:].to_numpy(), pred[e:])
                methods[name] = {"metrics": phases["all"], "phase_metrics": phases}
            rows.append({"seed": seed, "scenario": scenario, "label_delay_rows": label_delay, "effective_label_delay_rows": max(label_delay, 1), "event": event, "methods": methods, "event_metrics": {"precision": precision, "recall": recall, "f1": f1, "detection_delay_rows": first - event["event_start"] if first is not None and event["event_start"] is not None else None, "change_point_localization_error": abs(first - event["event_start"]) if first is not None and event["event_start"] is not None else None, "recovery_time_rows": recovery - event["event_end"] if recovery is not None and event["event_end"] is not None else None}})
    routing = [simulate_routing(n=n, seed=seed) for seed in seeds]
    return {"rows": rows, "routing": routing, "scope": "controlled steady/load/phase/drift/abrupt/recovery; fixed multimodel is a known-equation oracle; routing signal is synthetic and observable"}


def _transfer_frame(seed: int, scenario: str) -> tuple[pd.DataFrame, list[str]]:
    generated = simulate_known_truth(n=1200, seed=seed, scenario="clean")
    frame = generated["frame"].dropna().reset_index(drop=True)
    features = ["x_current", "x_lag3", "x_lag6"]
    if scenario == "target_shift":
        frame.loc[600:, "target"] += .35
    elif scenario == "covariate_shift":
        frame.loc[600:, features] += .4
    elif scenario == "regime_change":
        frame.loc[600:, "target"] = .95 * frame.loc[600:, "x_lag3"] + .10 * frame.loc[600:, "x_lag6"] + np.random.default_rng(seed + 1000).normal(0, .08, len(frame) - 600)
    elif scenario == "input_addition":
        frame["extra_sensor"] = np.random.default_rng(seed + 2000).normal(size=len(frame))
    elif scenario == "input_reduction":
        frame.loc[600:, "x_lag6"] = np.nan
    return frame, features


def _transfer_asset(features: list[str]) -> dict[str, Any]:
    return CapabilityAsset(
        capability_id="synthetic_lag_capability", version="2.0.0-matrix",
        observation={"asset_id": "synthetic_A", "target": "synthetic_target", "target_unit": "synthetic", "horizon_minutes": 60, "same_asset": True, "same_process": True},
        feature={"names": features, "count": len(features), "registry_version": "2.0.0"},
        model={"id": "ridge", "version": "2.0.0", "params": {"alpha": 1.0}},
        operator={"ids": ["op.sensor_lag"], "versions": {"op.sensor_lag": "2.0.0"}},
        process_knowledge={"source": "synthetic known equation", "industrial_causality_validated": False},
        strategy={"transfer_order": list(TRANSFER_ORDER), "fallback": "T1_direct", "deployment_allowed": False},
        evidence={"cross_device_validated": False, "field_deployment": False, "failure_boundaries": ["synthetic only", "no cross-device claim"]},
    ).to_dict()


def run_e6_matrix(seeds: list[int], budgets: tuple[int, ...] = (0, 20, 100, 200)) -> dict[str, Any]:
    rows = []; input_rows = []
    for seed in seeds:
        for scenario in ("target_shift", "covariate_shift", "regime_change"):
            frame, features = _transfer_frame(seed, scenario); source = frame.iloc[:600]; target_cal = frame.iloc[600:800]; target_test = frame.iloc[800:]
            context = make_context(source[features], source.target.to_numpy(), target_cal[features], source_alpha=1.0)
            direct = predict_strategy("T1_direct", context, target_test[features], {})
            for budget in budgets:
                labels = target_cal.iloc[:budget]; fitted = {}; methods = {"T1_direct": {"pred": direct, "labels": 0, "seconds": 0.0}}
                if budget:
                    start = time.perf_counter(); fitted["T0_from_scratch"] = fit_scratch(context, labels[features], labels.target.to_numpy(), alpha=1.0); methods["T0_from_scratch"] = {"pred": predict_strategy("T0_from_scratch", context, target_test[features], fitted), "labels": budget, "seconds": time.perf_counter() - start}
                    start = time.perf_counter(); fitted["T2_fine_tune"] = fit_fine_tune(context, labels[features], labels.target.to_numpy(), alpha=10.0); methods["T2_fine_tune"] = {"pred": predict_strategy("T2_fine_tune", context, target_test[features], fitted), "labels": budget, "seconds": time.perf_counter() - start}
                    start = time.perf_counter(); offset = float(np.mean(labels.target.to_numpy() - context.source_model.predict(labels[features]))); methods["capability_offset"] = {"pred": direct + offset, "labels": budget, "seconds": time.perf_counter() - start}
                start = time.perf_counter(); methods["T3_feature_alignment"] = {"pred": predict_strategy("T3_feature_alignment", context, target_test[features], fitted), "labels": 0, "seconds": time.perf_counter() - start}
                start = time.perf_counter(); methods["T4_CORAL"] = {"pred": predict_strategy("T4_coral", context, target_test[features], fitted), "labels": 0, "seconds": time.perf_counter() - start}
                selected = "T1_direct"
                if budget >= 40:
                    split = int(budget * .6); inner_train = labels.iloc[:split]; inner_val = labels.iloc[split:]
                    candidates = {"T1_direct": context.source_model.predict(inner_val[features]), "T3_feature_alignment": predict_strategy("T3_feature_alignment", context, inner_val[features], {}), "T4_CORAL": predict_strategy("T4_coral", context, inner_val[features], {})}
                    if len(inner_train) >= 20:
                        inner_fit = {"T0_from_scratch": fit_scratch(context, inner_train[features], inner_train.target.to_numpy(), 1.0), "T2_fine_tune": fit_fine_tune(context, inner_train[features], inner_train.target.to_numpy(), 10.0)}
                        candidates["T0_from_scratch"] = predict_strategy("T0_from_scratch", context, inner_val[features], inner_fit)
                        candidates["T2_fine_tune"] = predict_strategy("T2_fine_tune", context, inner_val[features], inner_fit)
                        inner_offset = float(np.mean(inner_train.target.to_numpy() - context.source_model.predict(inner_train[features])))
                        candidates["capability_offset"] = context.source_model.predict(inner_val[features]) + inner_offset
                    scores = {k: _rmse(inner_val.target.to_numpy(), v) for k, v in candidates.items()}
                    winner = min(scores, key=lambda k: (scores[k], k))
                    if scores[winner] < scores["T1_direct"] * .995:
                        selected = winner
                methods["capability_planner"] = {"pred": methods[selected]["pred"], "labels": methods[selected]["labels"], "seconds": methods[selected]["seconds"], "selected": selected}
                base_rmse = _rmse(target_test.target.to_numpy(), direct); metrics_out = {}
                for name, item in methods.items():
                    m = metrics(target_test.target.to_numpy(), item["pred"]); m.update({"target_labels": item["labels"], "adaptation_seconds": item["seconds"], "negative_transfer": bool(m["rmse"] > base_rmse), "recovery_rate": max(0.0, (base_rmse - m["rmse"]) / max(base_rmse, 1e-12))})
                    if "selected" in item: m["selected"] = item["selected"]
                    metrics_out[name] = m
                oracle_id = min((k for k in metrics_out if k != "capability_planner"), key=lambda k: (metrics_out[k]["rmse"], k))
                quality = {"oracle_selected": oracle_id, "matches_test_oracle": selected == oracle_id, "regret_rmse": float(metrics_out["capability_planner"]["rmse"] - metrics_out[oracle_id]["rmse"]), "evaluation_only": True}
                rows.append({"seed": seed, "scenario": scenario, "target_label_budget": budget, "methods": metrics_out, "strategy_selection_quality": quality})
        frame, features = _transfer_frame(seed, "input_reduction"); source = frame.iloc[:600]; target = frame.iloc[600:]; clean = target[features].copy(); clean["x_lag6"] = frame["x_current"].shift(6).iloc[600:]
        source_model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", Ridge(alpha=1))]).fit(source[features], source.target)
        direct = source_model.predict(target[features]); median = direct
        scaler = StandardScaler().fit(source[features]); knn = KNNImputer(n_neighbors=5, weights="distance").fit(scaler.transform(source[features]))
        knn_x = scaler.inverse_transform(knn.transform(scaler.transform(target[features])))
        knn_pred = source_model.predict(pd.DataFrame(knn_x, columns=features, index=target.index))
        reconstructed = source_model.predict(clean)
        input_rows.append({"seed": seed, "scenario": "input_reduction", "methods": {"T1_direct_median": metrics(target.target.to_numpy(), median), "M2_KNN": metrics(target.target.to_numpy(), knn_pred), "feature_reconstruction": metrics(target.target.to_numpy(), reconstructed)}, "reconstructed_feature": "x_lag6 from causal x_current.shift(6)"})
        added, features = _transfer_frame(seed, "input_addition"); source = added.iloc[:600]; target = added.iloc[600:]; model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", Ridge(alpha=1))]).fit(source[features], source.target)
        input_rows.append({"seed": seed, "scenario": "input_addition", "methods": {"T1_direct": metrics(target.target.to_numpy(), model.predict(target[features]))}, "extra_features_ignored": ["extra_sensor"]})
    decisions = []
    base = {"asset_id": "synthetic_A", "process": "synthetic_process", "target_unit": "percent", "horizon_minutes": 60, "available_features": ("x_current", "x_lag3", "x_lag6"), "feature_units": {f: "synthetic" for f in ("x_current", "x_lag3", "x_lag6")}, "same_asset": True, "same_process": True}
    for name, overrides in (("identical", {}), ("input_addition", {"available_features": ("x_current", "x_lag3", "x_lag6", "extra_sensor")}), ("imputable", {"available_features": ("x_current", "x_lag3"), "imputable_features": ("x_lag6",)}), ("reconstructable", {"available_features": ("x_current", "x_lag3"), "reconstructable_features": ("x_lag6",)}), ("target_labels", {"available_features": ("x_current", "x_lag3"), "target_labels": 200}), ("rebuild", {"available_features": (), "target_labels": 500}), ("cross_asset_blocked", {"same_asset": False, "cross_asset_authorized": False})):
        decisions.append({"scenario": name, **transfer_decision(["x_current", "x_lag3", "x_lag6"], {f: "synthetic" for f in ("x_current", "x_lag3", "x_lag6")}, TransferContract(**{**base, **overrides}))})
    return {"rows": rows, "input_rows": input_rows, "decisions": decisions, "capability_asset": _transfer_asset(["x_current", "x_lag3", "x_lag6"]), "scope": "controlled same-process transfer; T1/T2/T3/T4/T0 and KNN are explicit historical baselines; not cross-device evidence"}


def run_e7_matrix(seeds: list[int], n: int = 900, delays: tuple[int, ...] = (0, 3, 6)) -> dict[str, Any]:
    rows = []
    for seed in seeds:
        for delay in delays:
            rng = np.random.default_rng(seed); x = np.zeros(n)
            for i in range(1, n): x[i] = .82 * x[i - 1] + rng.normal(0, .5)
            lag = np.r_[np.full(3, np.nan), x[:-3]]; y = .75 * lag + rng.normal(0, .08, n); start, end = int(n * .55), int(n * .75); y[start:end] += 1.1
            frame = pd.DataFrame({"x": lag, "target": y}); train = frame.iloc[10:300].dropna(); model = Ridge(alpha=1).fit(train[["x"]], train.target); stable = model.predict(frame[["x"]].fillna(0)); radius = calibration_radius(train.target.to_numpy(), stable[train.index]); online = stable.copy(); ungated = stable.copy(); shadow = stable.copy(); gated = stable.copy(); candidate = stable.copy(); candidate[start:] -= .8
            released = deque(maxlen=30); rolling = deque(maxlen=12); rollback_at = None; active = False; proposals = 1; wrong_deployments = 0
            for i in range(n):
                j = i - max(delay, 1)
                if j >= 0 and np.isfinite(y[j]):
                    rolling.append(y[j] - stable[j]); released.append((j, y[j], stable[j], candidate[j]))
                if i >= 300: online[i] = stable[i] + .8 * (float(np.mean(rolling)) if rolling else 0.0)
                if i == start: active = True; wrong_deployments = 1
                if active and rollback_at is None and len(released) >= 20:
                    vals = list(released); candidate_rmse = _rmse([v[1] for v in vals], [v[3] for v in vals]); stable_rmse = _rmse([v[1] for v in vals], [v[2] for v in vals])
                    if candidate_rmse > stable_rmse * 1.10:
                        rollback_at = i; active = False
                ungated[i] = candidate[i] if i >= start else stable[i]
                gated[i] = candidate[i] if active else stable[i]
            methods = {"static": stable, "S3_online_residual": online, "ungated_wrong_update": ungated, "shadow_only": shadow, "gated": gated}
            method_metrics = {name: metrics(y[300:], pred[300:]) for name, pred in methods.items()}
            for name, m in method_metrics.items():
                m.update({"availability": float(np.isfinite(methods[name][300:]).mean()), "interval_coverage": interval_coverage(y[300:], methods[name][300:], radius), "interval_radius": radius, "interval_nominal": .95, "interval_calibration_split": "training residuals (pre-evaluation; in-sample)", "candidate_coverage": float(np.mean(methods[name][300:] != stable[300:])), "update_benefit": method_metrics["static"]["rmse"] - m["rmse"], "unsafe_output_rate": float(np.mean((methods[name][300:] < -5) | (methods[name][300:] > 5)))})
            shadow_candidate = metrics(y[300:], candidate[300:]); shadow_candidate.update({"interval_coverage": interval_coverage(y[300:], candidate[300:], radius), "interval_radius": radius, "interval_nominal": .95})
            rows.append({"seed": seed, "label_delay_rows": delay, "effective_label_delay_rows": max(delay, 1), "event_start": start, "event_end": end, "methods": method_metrics, "gate": {"rollback_at": rollback_at, "rollback_success": bool(rollback_at is not None and np.allclose(gated[rollback_at:], stable[rollback_at:])), "wrong_update_rate": float(wrong_deployments / proposals), "shadow_wrong_update_rate": 0.0, "ungated_wrong_update_rate": 1.0, "wrong_live_fraction": float(np.mean(gated[300:] != stable[300:])), "proposals": proposals, "wrong_deployments": wrong_deployments, "min_monitor_rows": 20, "degradation_threshold": .10}, "shadow_candidate": shadow_candidate, "scope": "controlled wrong update; labels released causally; not field safety evidence"})
    return {"rows": rows, "scope": "static, S3 online residual, ungated wrong update, shadow-only and gated rollback; causal label delays 0/3/6 rows; zero means next-row minimum; intervals calibrated on pre-evaluation training residuals"}


def run_e8_matrix(seeds: list[int], n: int = 1400, automl_seconds: float = 4.0) -> dict[str, Any]:
    base = run_e8(seeds, n)
    for row in base["rows"]:
        seed = row["seed"]; generated = simulate_known_truth(n=n, seed=seed, scenario="lag_hidden"); frame = generated["frame"]
        train = frame[frame.split == "train"].dropna(subset=["target"]); val = frame[frame.split == "validation"].dropna(subset=["target"]); test = frame[frame.split == "test"].dropna(subset=["target"])
        features = ["x_current", *[f"x_lag{i}" for i in range(1, 9)]]
        result = fit_automl(train, val, features, seed, automl_seconds)
        row["A7_external_automl"] = {"validation": result["validation"], "test": metrics(test.target.to_numpy(), result["model"].predict(test)), "features": features, "automl": result["automl"]}
    base["scope"] = "controlled E8: fixed rules, external FLAML AutoML, no Agent, and module ablations; not LLM or industrial gain"
    return base
