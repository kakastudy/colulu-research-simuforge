"""End-to-end Agentic Soft Sensing 2.0 architecture demonstration.

The orchestrator coordinates deterministic tools; it does not compute metrics or
bypass the independent validator. The demo uses synthetic known truth only.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer

from ..evaluation.metrics import metrics
from .contracts import Budget, CapabilityAsset, TransferContract, TRANSFER_ORDER
from .diagnosis import diagnose_synthetic
from .runtime import simulate_runtime
from .simulation import simulate_known_truth
from .transfer import transfer_decision
from .workflow import DiscoveryWorkflow, independent_gate


ROLE_DESCRIPTIONS = {
    "orchestrator": "任务分解、预算、调度；不直接计算或发布",
    "data_intelligence": "数据契约、时间切分、标签可用性",
    "predictability": "低精度原因、信息缺口、可预测性诊断",
    "process_knowledge": "工艺语义、约束、知识来源与适用边界",
    "feature_discovery": "假设驱动的因果特征与版本化算子",
    "model_architect": "模型候选、训练、验证与预算",
    "capability": "能力资产封装与版本化证据（工具步骤）",
    "adaptation": "直传、输入适配、重构、模型适配或拒绝",
    "runtime": "漂移、延迟标签、影子、回退与运行状态",
    "independent_validator": "独立准入、冻结测试、失败保持与审计",
}


def _fit(frame: pd.DataFrame, features: list[str]) -> dict[str, Any]:
    train = frame[frame.split == "train"].dropna(subset=["target"])
    val = frame[frame.split == "validation"].dropna(subset=["target"])
    model = Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True)), ("model", Ridge(alpha=1.0))])
    model.fit(train[features], train.target)
    pred = model.predict(val[features])
    return {"model": model, "features": features, "validation": metrics(val.target.to_numpy(), pred), "validation_predictions": pred}


def run_architecture(backend: str = "auto", seed: int = 101, fail_role: str | None = None) -> dict[str, Any]:
    generated = simulate_known_truth(n=1000, seed=seed, scenario="lag_hidden")
    frame = generated["frame"]
    budget = Budget(max_feature_candidates=12, max_model_trials=4, max_feature_count=12, max_seconds=60)

    def orchestrator(p):
        return {"budget": budget.to_dict(), "planner_source": "deterministic_rules", "llm_calls": 0}

    def data(p):
        if frame[frame.split == "train"].target_time.max() >= frame[frame.split == "validation"].target_time.min():
            raise ValueError("time split overlap")
        return {"contract": {"asset_id": "synthetic_A", "target": "synthetic_target", "target_unit": "synthetic", "horizon_minutes": 60, "release_lag_rows": 3, "scope": "synthetic controlled demo", "splits": {s: int((frame.split == s).sum()) for s in ("train", "validation", "test")}}}

    def predictability(p):
        dev = frame[frame.split.isin(["train", "validation"])]
        return {"diagnosis": diagnose_synthetic(dev, generated["available_features"])}

    def process(p):
        return {"knowledge": {"version": "2.0.0", "source": "declared synthetic lag contract; not industrial causality", "relations": [{"id": "declared_lag", "lag_rows": 3, "causal": True}], "constraints": {"physical_min": -5, "physical_max": 5}}}

    def feature(p):
        if fail_role == "feature_discovery":
            raise RuntimeError("controlled feature tool failure")
        features = ["x_current"]
        if p["diagnosis"]["primary_cause"] == "lag_information_gap":
            features += ["x_lag3", "x_lag6"]
        return {"features": features, "hypothesis": "H_lag_information_gap", "operator_versions": {"op.sensor_lag": "2.0.0"}}

    def model(p):
        baseline = _fit(frame, ["x_current"]); candidate = _fit(frame, p["features"])
        return {"baseline": baseline, "candidate": candidate, "candidates": [{"id": "base", "features": baseline["features"], "validation": baseline["validation"]}, {"id": "hypothesis_driven", "features": candidate["features"], "validation": candidate["validation"]}]}

    def capability(p):
        candidate = p["candidate"]
        asset = CapabilityAsset(
            capability_id="synthetic_agentic_system_demo", version="2.0.0-matrix",
            observation=p["contract"], feature={"names": candidate["features"], "registry_version": "2.0.0"},
            model={"id": "ridge", "version": "2.0.0", "params": {"alpha": 1.0}},
            operator={"ids": ["op.sensor_lag"], "versions": p["operator_versions"]}, process_knowledge=p["knowledge"],
            strategy={"transfer_order": list(TRANSFER_ORDER), "fallback": "base", "deployment_allowed": False},
            evidence={"validation": candidate["validation"], "cross_device_validated": False, "field_deployment": False},
        )
        return {"asset": asset.to_dict()}

    def adaptation(p):
        contract = TransferContract(asset_id="synthetic_A", process="synthetic", target_unit="synthetic", horizon_minutes=60, available_features=tuple(p["features"]), feature_units={f: "synthetic" for f in p["features"]}, same_asset=True, same_process=True)
        return {"adaptation": transfer_decision(p["features"], {f: "synthetic" for f in p["features"]}, contract)}

    def runtime(p):
        result = simulate_runtime(n=900, seed=seed, label_delay=3)
        return {"runtime": {"scope": result["scope"], "rollback_success": result["event"]["rollback_success"], "detection_delay_rows": result["event"]["detection_delay_rows"], "label_delay_rows": result["label_delay_rows"]}}

    def validator(p):
        if p.get("error"):
            return {"gate": {"decision": "keep_baseline", "reasons": ["tool_failure", p["error"]["node"]], "deployment_allowed": False}}
        gate = independent_gate(p["candidate"], p["baseline"], {"min_rows": 100, "min_validation_improvement": .005, "physical_min": -5, "physical_max": 5})
        test = frame[frame.split == "test"].dropna(subset=["target"])
        frozen = p["candidate"] if gate["decision"] == "shadow_only" else p["baseline"]
        pred = frozen["model"].predict(test[frozen["features"]])
        return {"gate": gate, "frozen_test": metrics(test.target.to_numpy(), pred), "selected": "hypothesis_driven" if gate["decision"] == "shadow_only" else "base"}

    roles = {"orchestrator": orchestrator, "data_intelligence": data, "predictability": predictability, "process_knowledge": process, "feature_discovery": feature, "model_architect": model, "capability": capability, "adaptation": adaptation, "runtime": runtime, "independent_validator": validator}
    order = tuple(roles)
    state = DiscoveryWorkflow(roles, backend=backend, order=order).run({})
    safe = {k: v for k, v in state.items() if k not in ("baseline", "candidate")}
    safe["roles"] = ROLE_DESCRIPTIONS
    safe["role_order"] = list(order)
    safe["scope"] = "synthetic end-to-end architecture; no industrial deployment or LLM claim"
    return safe
