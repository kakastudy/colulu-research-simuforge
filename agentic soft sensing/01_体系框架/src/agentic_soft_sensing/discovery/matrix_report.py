"""Chinese full-matrix report with offline figures and explicit evidence boundaries."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np


def _fmt(value, digits=4):
    if value is None or (isinstance(value, (float, np.floating)) and not np.isfinite(value)):
        return "—"
    return f"{value:.{digits}f}" if isinstance(value, (float, int, np.floating)) else str(value)


def _mean(values):
    vals = [v for v in values if v is not None and np.isfinite(v)]
    return float(np.mean(vals)) if vals else None


def _architecture(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="470" viewBox="0 0 1400 470">
<rect width="1400" height="470" fill="#ffffff"/>
<style>text{font-family:DejaVu Sans,Arial,sans-serif}.h{font-size:26px;font-weight:700;fill:#0f172a}.n{font-size:17px;font-weight:700;fill:#0f172a}.s{font-size:12px;fill:#475569}</style>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#64748b"/></marker></defs>
<text x="35" y="42" class="h">Agentic Soft Sensing 2.0: role-based system and independent governance</text>
<rect x="35" y="80" width="260" height="80" rx="12" fill="#e0f2fe" stroke="#0284c7"/><text x="50" y="110" class="n">Orchestrator</text><text x="50" y="136" class="s">budget, scheduling, role coordination</text>
<rect x="325" y="80" width="240" height="80" rx="12" fill="#ede9fe" stroke="#7c3aed"/><text x="340" y="110" class="n">Data Intelligence</text><text x="340" y="136" class="s">schema, time, labels, privacy</text>
<rect x="595" y="80" width="240" height="80" rx="12" fill="#dcfce7" stroke="#16a34a"/><text x="610" y="110" class="n">Predictability</text><text x="610" y="136" class="s">quality, information gap, residual</text>
<rect x="865" y="80" width="240" height="80" rx="12" fill="#ffedd5" stroke="#ea580c"/><text x="880" y="110" class="n">Feature Discovery</text><text x="880" y="136" class="s">causal operators, hypotheses</text>
<rect x="1135" y="80" width="230" height="80" rx="12" fill="#fef3c7" stroke="#d97706"/><text x="1150" y="110" class="n">Model Architect</text><text x="1150" y="136" class="s">fixed, manual, FLAML, Agent</text>
<path d="M295 120 H325 M565 120 H595 M835 120 H865 M1105 120 H1135" stroke="#64748b" stroke-width="2" marker-end="url(#a)"/>
<rect x="35" y="220" width="260" height="80" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="50" y="250" class="n">Process Knowledge</text><text x="50" y="276" class="s">semantics, constraints, graybox</text>
<rect x="325" y="220" width="240" height="80" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="340" y="250" class="n">Capability Asset</text><text x="340" y="276" class="s">observation + feature + model</text>
<rect x="595" y="220" width="240" height="80" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="610" y="250" class="n">Adaptation</text><text x="610" y="276" class="s">direct to reconstruct / reject</text>
<rect x="865" y="220" width="240" height="80" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="880" y="250" class="n">Runtime</text><text x="880" y="276" class="s">delay, drift, shadow, rollback</text>
<rect x="1135" y="220" width="230" height="80" rx="12" fill="#fee2e2" stroke="#dc2626"/><text x="1150" y="250" class="n">Independent Validator</text><text x="1150" y="276" class="s">last node; keep / shadow only</text>
<path d="M1250 160 V220 M1105 260 H1135 M835 260 H865 M565 260 H595 M295 260 H325 M165 160 V220" stroke="#64748b" stroke-width="2" marker-end="url(#a)" fill="none"/>
<text x="35" y="365" class="s">The planner proposes allowlisted hypotheses and budgets; deterministic tools compute; the validator cannot be disabled.</text>
<text x="35" y="395" class="s">Capability = Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence.</text>
<text x="35" y="425" class="s">LangGraph is orchestration, not an LLM. Real industrial rows/labels are never sent to an external model by default.</text>
</svg>'''
    path.write_text(svg, encoding="utf-8")


def _figures(output: Path, result: dict[str, Any]) -> list[str]:
    paths = ["figures/architecture.svg"]; _architecture(output / paths[0])
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return paths
    real = result.get("real")
    if real and real.get("rows"):
        fig, axes = plt.subplots(2, 2, figsize=(10, 7)); axes = axes.ravel()
        for ax, row in zip(axes, real["rows"]):
            names = ["A0_full_agent", "A7_external_automl", "A8_fixed_rules", "A9_no_agent"]
            vals = [row["strategies"][n]["holdout_rmse"]["mean"] for n in names]
            ax.bar(["Agent", "FLAML", "Rules", "PLS"], vals, color=["#0f766e", "#2563eb", "#ea580c", "#64748b"]); ax.set_title(f"lag {row['release_lag_minutes']} / {row['fold']}"); ax.set_ylabel("RMSE (Si percentage points)"); ax.grid(axis="y", alpha=.2)
        fig.suptitle("Nested real E8 comparison (outer test sealed)"); fig.tight_layout(); fig.savefig(output / "figures" / "real_e8.png", dpi=170); plt.close(fig); paths.append("figures/real_e8.png")
    synthetic = result.get("synthetic")
    if synthetic:
        rows = synthetic["E5"]["rows"]; scenarios = list(dict.fromkeys(r["scenario"] for r in rows)); names = ["global", "S3_online_residual", "drift_retrain"]
        fig, ax = plt.subplots(figsize=(10, 4.5)); x = np.arange(len(scenarios)); width = .22
        for i, name in enumerate(names):
            vals = [_mean([r["methods"][name]["metrics"]["rmse"] for r in rows if r["scenario"] == s]) for s in scenarios]
            ax.bar(x + (i - 1) * width, vals, width, label=name)
        ax.set_xticks(x, scenarios, rotation=20, ha="right"); ax.set_ylabel("RMSE"); ax.set_title("E5 controlled event comparison"); ax.legend(); ax.grid(axis="y", alpha=.2); fig.tight_layout(); fig.savefig(output / "figures" / "e5_events.png", dpi=170); plt.close(fig); paths.append("figures/e5_events.png")
        rows = synthetic["E7"]["rows"]; names = ["static", "S3_online_residual", "ungated_wrong_update", "shadow_only", "gated"]
        fig, ax = plt.subplots(figsize=(9, 4.5)); x = np.arange(len(names)); vals = [_mean([r["methods"][n]["rmse"] for r in rows]) for n in names]
        ax.bar(x, vals, color=["#64748b", "#2563eb", "#dc2626", "#f59e0b", "#0f766e"]); ax.set_xticks(x, ["static", "S3", "ungated", "shadow", "gated"]); ax.set_ylabel("RMSE"); ax.set_title("E7 controlled safety comparison (all label delays)"); ax.grid(axis="y", alpha=.2); fig.tight_layout(); fig.savefig(output / "figures" / "e7_safety.png", dpi=170); plt.close(fig); paths.append("figures/e7_safety.png")
    return paths


def _coverage(result: dict[str, Any]) -> list[dict[str, Any]]:
    real = bool(result.get("real")); synthetic = bool(result.get("synthetic")); architecture = bool(result.get("architecture"))
    return [
        {"id": "E1", "status": "executed" if synthetic else "not_in_suite", "scope": "known-truth + real nested diagnosis", "comparators": ["fixed_rules", "statistical", "agent_hybrid", "known_truth"]},
        {"id": "E2", "status": "executed" if real else "not_in_suite", "scope": "real nested; raw/base, manual, training-ranked automatic, Agent union", "comparators": ["base", "manual", "automatic", "agent"]},
        {"id": "E3", "status": "executed" if real else "not_in_suite", "scope": "real nested; fixed, manual, external FLAML, Agent, fixed rules", "comparators": ["fixed_pls", "fixed_rf", "manual", "FLAML", "agent", "fixed_rules"]},
        {"id": "E4", "status": "executed" if synthetic else "not_in_suite", "scope": "synthetic known equation + regime; real process feature comparison retained", "comparators": ["raw", "data_lag", "process_feature", "constrained", "graybox_oracle"]},
        {"id": "E5", "status": "executed" if synthetic else "not_in_suite", "scope": "steady/load/phase/drift/abrupt/recovery + routing", "comparators": ["global", "fixed_multimodel_oracle", "S3_online_residual", "drift_retrain", "dynamic_router"]},
        {"id": "E6", "status": "executed" if synthetic and real else "partial_suite", "scope": "synthetic T1/T2/T3/T4/T0/KNN + real controlled missing/reconstruction", "comparators": ["T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_CORAL", "T0_from_scratch", "M2_KNN", "capability_planner"]},
        {"id": "E7", "status": "executed" if synthetic and real else "partial_suite", "scope": "synthetic delays + real nested controlled wrong update", "comparators": ["static", "S3_online_residual", "ungated", "shadow_only", "gated"]},
        {"id": "E8", "status": "executed" if synthetic and real else "partial_suite", "scope": "synthetic module ablations + real nested A0–A9", "comparators": ["A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7_FLAML", "A8_fixed_rules", "A9_no_agent"]},
        {"id": "architecture", "status": "executed" if architecture else "not_in_suite", "scope": "9 roles + capability asset tool; normal and failure path", "comparators": ["local", "langgraph", "mandatory_validator"]},
        {"id": "real_cross_device", "status": "blocked", "scope": "external heterogeneous asset: units, shared feature mapping, timestamps, release protocol and authorization", "comparators": ["not_executed"]},
        {"id": "real_cross_process", "status": "blocked", "scope": "external process: process/target semantics and authorization not available", "comparators": ["not_executed"]},
        {"id": "real_field_runtime", "status": "not_executed", "scope": "field regime labels, production approval and long-term runtime not available", "comparators": ["controlled_simulation_only"]},
    ]


def write_matrix_report(output: Path, result: dict[str, Any]) -> Path:
    output.mkdir(parents=True, exist_ok=True); figures = _figures(output, result); manifest = result.get("manifest", {}); real = result.get("real"); synthetic = result.get("synthetic"); architecture = result.get("architecture")
    lines = ["# Agentic Soft Sensing 2.0：完整对比与消融实验报告", "", "> 核心仍是搭建可编排、可验证、可迁移、可回退的 Agentic Soft Sensing 体系；模型精度只是体系能力的一部分。", "", f"- 运行时间：`{manifest.get('run_id', '—')}`；后端：`{manifest.get('backend', '—')}`；外部 AutoML：`FLAML {manifest.get('automl', {}).get('version', '—')}`。", "- 原始 2.0 外层验证/最终测试标签不参与本轮选择或评价；仅用时间元数据确定原 70% 边界，外层 Si 值不物化。历史报告、论文、博客不覆盖。", "- 默认不调用 LLM；工业行/标签不发送。FLAML 只作为外部 AutoML 对照，不是 Agent。", "", "## 1. 体系架构与职责", "", "![体系架构](figures/architecture.svg)", "", "| 角色 | 职责 | 实现边界 |", "|---|---|---|", "| Orchestrator | 预算、调度、失败安全 | 确定性状态图；不计算指标或绕过门控 |", "| Data Intelligence | 契约、时间、标签可用性 | 因果特征与训练/验证隔离 |", "| Predictability | 低精度诊断、信息缺口 | 关联与残差只形成假设 |", "| Feature Discovery | 时滞、滚窗、差分、工艺算子 | 版本化、训练排序、验证选择 |", "| Model Architect | 固定、人工、FLAML、Agent 候选 | 数值计算由确定性工具执行 |", "| Process Knowledge | 语义、单位、约束、灰箱 | 工业因果未验证 |", "| Adaptation | 直传→输入适配→特征重构→模型适配→重建→拒绝 | 跨设备授权缺失则拒绝 |", "| Runtime | 延迟标签、漂移、影子、回退 | 受控事件，不是现场安全证据 |", "| Independent Validator | 最后执行；准入、冻结测试、失败保持 | 不能由规划器关闭，最多 `shadow_only` |", "", "能力资产统一为 `Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence`；模型、特征、算子、知识、策略分别记录版本与证据。", ""]
    if architecture:
        normal = architecture["normal"]; failure = architecture["failure"]
        lines += [f"端到端演示：实际后端 `{normal.get('backend')}`，角色轨迹 {len(normal.get('trace', []))} 步，选择 `{normal.get('selected')}`，门控 `{normal.get('gate', {}).get('decision')}`。注入特征工具失败后，独立验证器仍执行并返回 `{failure.get('gate', {}).get('decision')}`；后续角色被跳过。", ""]
    lines += ["## 2. 新方案覆盖矩阵", "", "| 实验 | 执行状态 | 对照/消融范围 |", "|---|---|---|"]
    for row in _coverage(result):
        lines.append(f"| {row['id']} | `{row['status']}` | {row['scope']}；{', '.join(row['comparators'])} |")
    lines += ["", "真实跨设备/跨工艺、现场工况标签、生产审批与长期运行仍未验证；不能用同设备时间 holdout 或仿真替代。", "", "## 3. 数据隔离与预算", "", "- 原始 70/15/15 切分保留；先仅用时间元数据计算共同目标，再只读取开发行的 Si/过程值。本轮只使用原始 70% 训练段，两个扩展窗口折的 holdout 互不重叠且均晚于各自训练/验证。", "- 每折只用训练集做特征排序/预处理，用内层验证选择；holdout 仅评价冻结候选。原始外层验证与最终测试不参与新一轮选择。", "- 真实树模型与 FLAML 使用种子 42/43/44；FLAML 每次 8 秒，估计器 `lgbm/rf/extra_tree`，用内层验证选择，`retrain_full=False`；外部搜索不访问 holdout。", "- 合成 E1/E4–E8 使用 holdout 种子 101/102/103；合成 FLAML 每次 4 秒，预算明确记录。", ""]
    if real:
        lines += ["## 4. 真实 E2/E3/E8：嵌套对照", "", "| 延迟 | 折 | 固定最强 | A0 Agent | A7 FLAML | A8 固定规则 | A9 固定 PLS | A0 门控 |", "|---:|---|---|---:|---:|---:|---:|---|"]
        for row in real["rows"]:
            st = row["strategies"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | `{row['fixed_best_id']}` | {_fmt(st['A0_full_agent']['holdout_rmse']['mean'])} | {_fmt(st['A7_external_automl']['holdout_rmse']['mean'])} | {_fmt(st['A8_fixed_rules']['holdout_rmse']['mean'])} | {_fmt(st['A9_no_agent']['holdout_rmse']['mean'])} | `{row['gate']['decision']}` |")
        lines += ["", "| 延迟 | 折 | A1 无诊断 | A2 无特征发现 | A3 无模型搜索 | A4 无工艺知识 | A5 无验证器 | A6 无迁移规划 |", "|---:|---|---:|---:|---:|---:|---:|---:|"]
        for row in real["rows"]:
            st = row["strategies"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | {_fmt(st['A1_no_diagnosis']['holdout_rmse']['mean'])} | {_fmt(st['A2_no_feature_discovery']['holdout_rmse']['mean'])} | {_fmt(st['A3_no_model_search']['holdout_rmse']['mean'])} | {_fmt(st['A4_no_process_knowledge']['holdout_rmse']['mean'])} | {_fmt(st['A5_no_validator']['holdout_rmse']['mean'])} | {_fmt(st['A6_no_transfer_planning']['holdout_rmse'])} |")
        lines += ["", "A1 使用人工特征但关闭诊断假设；A2 只用基础特征；A3 保留 Agent 特征但固定 Ridge；A4 去掉工艺特征；A5 取消改善门槛但不授权部署；A6 使用与 A0 相同的 E3 选中资产，受控缺失下关闭迁移规划。A7 是实际 FLAML，不是项目内 AutoML 风格。", "", "| 延迟 | 折 | E2 最佳特征 | 基础 | 人工 | 自动排序 | Agent | 工艺 |", "|---:|---|---|---:|---:|---:|---:|---:|"]
        for row in real["rows"]:
            fm = row["feature_metrics"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | `{row['feature_winner']}` | {_fmt(fm['feature_base_ridge10']['holdout']['rmse'])} | {_fmt(fm['feature_manual_ridge10']['holdout']['rmse'])} | {_fmt(fm['feature_auto_ridge10']['holdout']['rmse'])} | {_fmt(fm['feature_agent_union_ridge10']['holdout']['rmse'])} | {_fmt(fm['feature_process_ridge10']['holdout']['rmse'])} |")
        lines += ["", "特征稳定性：" + "; ".join(f"{r['release_lag_minutes']} 分钟 top20 Jaccard {_fmt(r['top20_jaccard'])}" for r in real.get("feature_stability", [])) + "。", ""]
        a0 = [r["strategies"]["A0_full_agent"]["holdout_rmse"]["mean"] for r in real["rows"]]
        pls = [r["strategies"]["A9_no_agent"]["holdout_rmse"]["mean"] for r in real["rows"]]
        ext = [r["strategies"]["A7_external_automl"]["holdout_rmse"]["mean"] for r in real["rows"]]
        rules = [r["strategies"]["A8_fixed_rules"]["holdout_rmse"]["mean"] for r in real["rows"]]
        lines += [f"负结果：A0 在 {sum(a < b for a, b in zip(a0, pls))}/{len(a0)} 个真实折优于固定 PLS，在 {sum(a < b for a, b in zip(a0, ext))}/{len(a0)} 个折优于 FLAML，在 {sum(a < b for a, b in zip(a0, rules))}/{len(a0)} 个折优于固定规则。A0 的研发门控在 fold1 为 `shadow_only`，fold2 为 `keep_baseline`；不构成工业增益证据。", "E2 自动排序是项目内训练相关性排序；A7 外部 FLAML 在 E3/E8 使用该自动特征集做模型搜索，不声称 FLAML 独立完成特征发现。", ""]
        candidates = real.get("candidates", [])
        if candidates:
            total = sum(float(r.get("fit_seconds", 0) or 0) for r in candidates)
            trials = sum(int((r.get("automl") or {}).get("trials", 0)) for r in candidates)
            ids = len({r["candidate_id"] for r in candidates if r["release_lag_minutes"] == real["rows"][0]["release_lag_minutes"] and r["fold"] == real["rows"][0]["fold"]})
            lines += [f"研发成本：{len(candidates)} 次候选拟合（每折 {ids} 类），候选拟合合计 {_fmt(total, 2)} 秒；FLAML 共记录 {trials} 个配置（计数来自 `config_history`，不等于所有内部尝试）。", ""]
        if "figures/real_e8.png" in figures: lines += ["![真实嵌套 E8](figures/real_e8.png)", ""]
    if synthetic:
        e1 = synthetic["E1"]
        lines += ["## 5. E1 已知真值诊断对照", "", "| 方法 | 主因准确率 | 原因召回 | 误报率 | 样本数 |", "|---|---:|---:|---:|---:|"]
        for name, value in e1["summary"].items(): lines.append(f"| `{name}` | {_fmt(value['accuracy'])} | {_fmt(value['cause_recall'])} | {_fmt(value['false_positive_rate'])} | {value['n']} |")
        lines += ["", "固定规则基线只看质量/契约阈值，统计基线只看相关性/分块变化；混合 Agent 同时使用两类证据。已知真值只用于评价，不传给诊断器。", "", "| 已知场景 | 干预前 RMSE | 干预后 RMSE | 说明 |", "|---|---:|---:|---|"]
        for scenario in dict.fromkeys(r["scenario"] for r in e1["interventions"]["rows"]):
            subset = [r for r in e1["interventions"]["rows"] if r["scenario"] == scenario]
            before = _mean([r["baseline"]["test"]["rmse"] for r in subset]); after = _mean([r["intervention"]["test"]["rmse"] for r in subset])
            applied = sum(r["intervention_applied"] for r in subset)
            lines.append(f"| `{scenario}` | {_fmt(before)} | {_fmt(after)} | {'针对性干预' if applied else '未干预/未提供恢复算子'} ({applied}/{len(subset)}) |")
        lines += ["", "## 6. E4 工艺知识与约束", "", "| 方法 | 测试 RMSE 均值 | 约束违反率 | 说明 |", "|---|---:|---:|---|"]
        for name in ("raw_current", "data_lag", "process_feature", "constrained", "graybox_oracle"):
            vals = [r["methods"][name]["test"]["rmse"] for r in synthetic["E4"]["rows"]]
            violations = [r["methods"][name].get("constraint_violation_rate") for r in synthetic["E4"]["rows"] if r["methods"][name].get("constraint_violation_rate") is not None]
            lines.append(f"| `{name}` | {_fmt(_mean(vals))} | {_fmt(_mean(violations)) if violations else '—'} | {'已知方程 oracle' if name == 'graybox_oracle' else '仿真对照'} |")
        lines += ["", "约束模型使用非负滞后系数；灰箱使用已知工况方程，仅作仿真上界。不同工况 RMSE 已写入 JSON。", "", "## 7. E5 多阶段与突变", "", "| 场景 | 全局 | S3 在线残差 | 漂移检测后重训 | 固定多模型 oracle | 事件 F1 | 检测延迟 | 恢复时间 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for scenario in dict.fromkeys(r["scenario"] for r in synthetic["E5"]["rows"]):
            subset = [r for r in synthetic["E5"]["rows"] if r["scenario"] == scenario]
            vals = {name: _mean([r["methods"][name]["metrics"]["rmse"] for r in subset]) for name in ("global", "S3_online_residual", "drift_retrain", "fixed_multimodel_oracle")}
            lines.append(f"| `{scenario}` | {_fmt(vals['global'])} | {_fmt(vals['S3_online_residual'])} | {_fmt(vals['drift_retrain'])} | {_fmt(vals['fixed_multimodel_oracle'])} | {_fmt(_mean([r['event_metrics']['f1'] for r in subset]))} | {_fmt(_mean([r['event_metrics']['detection_delay_rows'] for r in subset]))} | {_fmt(_mean([r['event_metrics']['recovery_time_rows'] for r in subset]))} |")
        lines += ["", "| 路由方法 | 测试 RMSE 均值 | 说明 |", "|---|---:|---|"]
        for name in ("global", "fixed_multimodel_oracle", "dynamic_router"):
            vals = [r["metrics"][name]["rmse"] for r in synthetic["E5"]["routing"]]
            lines.append(f"| `{name}` | {_fmt(_mean(vals))} | {'已知工况 oracle' if name == 'fixed_multimodel_oracle' else '可观测合成工况信号' if name == 'dynamic_router' else '全局基线'} |")
        lines += ["", "路由对照：全局、固定多模型 oracle、可观测合成工况信号下的动态路由。固定多模型使用已知工况，不能当作现场可用模型。漂移后重训在突发扰动/恢复中不一定优于 S3 或静态，已保留负结果。", ""]
        if "figures/e5_events.png" in figures: lines += ["![E5 事件对照](figures/e5_events.png)", ""]
        lines += ["## 8. E6 能力迁移", "", "| 场景 | 预算 | T1 直传 | T2 微调 | T3 对齐 | T4 CORAL | T0 重训 | 能力规划 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for scenario in dict.fromkeys(r["scenario"] for r in synthetic["E6"]["rows"]):
            for budget in dict.fromkeys(r["target_label_budget"] for r in synthetic["E6"]["rows"]):
                subset = [r for r in synthetic["E6"]["rows"] if r["scenario"] == scenario and r["target_label_budget"] == budget]
                def val(name): return _mean([r["methods"].get(name, {}).get("rmse") for r in subset])
                lines.append(f"| `{scenario}` | {budget} | {_fmt(val('T1_direct'))} | {_fmt(val('T2_fine_tune'))} | {_fmt(val('T3_feature_alignment'))} | {_fmt(val('T4_CORAL'))} | {_fmt(val('T0_from_scratch'))} | {_fmt(val('capability_planner'))} |")
        lines += ["", "能力规划使用目标标签预算内的时序内层验证选择；证据不足时保持 T1。负迁移、恢复率、适配时间和标签需求均记录在 JSON/CSV。", "", "| 合成输入变化 | T1/中位数 | M2 KNN | 因果重构 |", "|---|---:|---:|---:|"]
        for scenario in dict.fromkeys(r["scenario"] for r in synthetic["E6"]["input_rows"]):
            subset = [r for r in synthetic["E6"]["input_rows"] if r["scenario"] == scenario]
            def input_val(name): return _mean([r["methods"][name]["rmse"] for r in subset if name in r["methods"]])
            lines.append(f"| `{scenario}` | {_fmt(input_val('T1_direct_median' if scenario == 'input_reduction' else 'T1_direct'))} | {_fmt(input_val('M2_KNN'))} | {_fmt(input_val('feature_reconstruction'))} |")
        quality = [r["strategy_selection_quality"] for r in synthetic["E6"]["rows"]]
        lines += ["", f"策略选择质量（事后评价，不参与选择）：{sum(r['matches_test_oracle'] for r in quality)}/{len(quality)} 次与可用策略的 holdout 最优 ID 一致，平均 regret RMSE {_fmt(_mean([r['regret_rmse'] for r in quality]))}。", ""]
    if real:
        lines += ["### 真实同设备受控缺失与重构", "", "| 延迟 | 折 | T1 直传/中位数 | M2 KNN | 能力规划 | 重构前 | 重构后 |", "|---:|---|---:|---:|---:|---:|---:|"]
        for row in real["E6"]:
            m = row["methods"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | {_fmt(m['T1_direct_median']['rmse'])} | {_fmt(m['M2_KNN']['rmse'])} | {_fmt(m['capability_planner']['rmse'])} | {_fmt(m['feature_reconstruction_baseline']['rmse'])} | {_fmt(m['feature_reconstruction']['rmse'])} |")
        lines += ["", "输入增加时额外变量被忽略；人工资产的 `diff6h__Th` 可由 `latest__Th - lag6h__Th` 因果重构。A0 资产另测 `pressure_balance_residual` 的依赖重构；折2 回退至固定 Persistence 时无对应可重构特征。KNN 参考集只用训练数据；能力规划用内层验证选择，未用 holdout 调参。", "", "| 延迟 | 折 | A0 E3 资产 | A6 无规划/中位数 | A6 有规划 | 重构特征 | 重构前 | 重构后 |", "|---:|---|---|---:|---:|---|---:|---:|"]
        for row in real["E6"]:
            a = row["agent_asset_e6"]; m = a["methods"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | `{a['source_candidate']}` | {_fmt(m['T1_direct_median']['rmse'])} | {_fmt(m['capability_planner']['rmse'])} | `{a.get('reconstruction_feature') or '—'}` | {_fmt(m['feature_reconstruction_baseline']['rmse'])} | {_fmt(m['feature_reconstruction']['rmse'])} |")
        lines += [""]
    if synthetic:
        lines += ["## 9. E7 长期运行与安全演进", "", "| 标签延迟（行） | 静态 | S3 在线残差 | 无门控错误更新 | 影子 | 门控 | 回退成功 | 门控错误输出占比 |", "|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for delay in dict.fromkeys(r["label_delay_rows"] for r in synthetic["E7"]["rows"]):
            subset = [r for r in synthetic["E7"]["rows"] if r["label_delay_rows"] == delay]
            vals = {n: _mean([r["methods"][n]["rmse"] for r in subset]) for n in ("static", "S3_online_residual", "ungated_wrong_update", "shadow_only", "gated")}
            lines.append(f"| {delay} | {_fmt(vals['static'])} | {_fmt(vals['S3_online_residual'])} | {_fmt(vals['ungated_wrong_update'])} | {_fmt(vals['shadow_only'])} | {_fmt(vals['gated'])} | {sum(r['gate']['rollback_success'] for r in subset)}/{len(subset)} | {_fmt(_mean([r['gate']['wrong_live_fraction'] for r in subset]))} |")
        lines += ["", "| 标签延迟（行） | 静态区间覆盖 | S3 区间覆盖 | 无门控区间覆盖 | 影子区间覆盖 | 门控区间覆盖 |", "|---:|---:|---:|---:|---:|---:|"]
        for delay in dict.fromkeys(r["label_delay_rows"] for r in synthetic["E7"]["rows"]):
            subset = [r for r in synthetic["E7"]["rows"] if r["label_delay_rows"] == delay]
            vals = {n: _mean([r["methods"][n]["interval_coverage"] for r in subset]) for n in ("static", "S3_online_residual", "ungated_wrong_update", "shadow_only", "gated")}
            lines.append(f"| {delay} | {_fmt(vals['static'])} | {_fmt(vals['S3_online_residual'])} | {_fmt(vals['ungated_wrong_update'])} | {_fmt(vals['shadow_only'])} | {_fmt(vals['gated'])} |")
        lines += ["", "区间名义覆盖 95%；半宽为预评估训练残差绝对值的 95% 分位数（合成），真实用内层验证残差。`wrong_update_rate` 表示首次错误提案是否上线（本受控实验为 1/1）；`wrong_live_fraction` 是实际错误输出占比，门控可在少量行后回退。零延迟为最小可用延迟 1 行：`max(delay,1)`，不假装同一行发布。", ""]
        if "figures/e7_safety.png" in figures: lines += ["![E7 安全对照](figures/e7_safety.png)"]
    if real:
        lines += ["", "| 真实延迟 | 折 | 静态 | S3 在线残差 | 无门控错误更新 | 影子 | 门控 | 回退成功 | 门控区间覆盖 | 门控错误输出占比 |", "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for row in real["E7"]:
            m = row["methods"]
            lines.append(f"| {row['release_lag_minutes']} | {row['fold']} | {_fmt(m['static']['rmse'])} | {_fmt(m['S3_online_residual']['rmse'])} | {_fmt(m['ungated_wrong_update']['rmse'])} | {_fmt(m['shadow_only']['rmse'])} | {_fmt(m['gated']['rmse'])} | {row['gate']['rollback_success']} | {_fmt(m['gated']['interval_coverage'])} | {_fmt(row['gate']['wrong_live_fraction'])} |")
        lines += ["", "真实 E7 只在同设备嵌套 holdout 上注入受控错误更新；不是现场故障。标签按 `target_time + release_lag <= origin` 因果发布；S3 为历史在线残差基线。", ""]
    if synthetic:
        lines += ["## 10. 合成 E8 消融与外部 AutoML", "", "| 变体 | 测试 RMSE 均值 | 说明 |", "|---|---:|---|"]
        for name in ("A0_full_agent", "A1_no_diagnosis", "A2_no_feature_discovery", "A3_no_model_search", "A4_no_process_knowledge", "A4_full_process_knowledge", "A6_no_transfer_planning", "A6_full_transfer_planning", "A7_external_automl", "A8_fixed_rules", "A9_no_agent"):
            vals = [r[name]["test"]["rmse"] for r in synthetic["E8"]["rows"] if name in r]
            if vals: lines.append(f"| `{name}` | {_fmt(_mean(vals))} | {'外部 FLAML，预算 4 秒/种子' if name == 'A7_external_automl' else '受控消融'} |")
        lines += ["", "A5 无验证器为沙箱反例：注入越界候选，完整门控拒绝；绕过门控会产生不安全动作。固定规则可与 Agent 并列，不能归因于 LLM。", ""]
    lines += ["## 11. 结论与边界", "", "- 已执行新方案内可在当前数据与环境下落地的对照/消融；真实跨设备/异构输入、跨工艺、未见真实工况、现场故障、生产审批及长期运行仍未验证，不能伪造。", "- Agentic 体系的核心是职责分工、假设驱动工具调用、能力资产、独立验证与失败保持；不是只比较一个模型。", "- 任何 Agent 收益都必须同时与固定强基线、人工、外部 AutoML 和固定规则对照；本报告保留负结果与并列。", "- 外部 FLAML 有明确时间预算，结果不是 AutoML 的性能上界；字面 LLM 未运行，不归因于 LLM。真实 A0 未稳定优于固定 PLS/FLAML/规则；合成固定规则可并列，门控主要贡献是安全回退而非普遍精度提升。", "", "## 12. 复现与产物", "", "```bash", "pip install -e '.[automl,orchestration,visualization]'", "python run.py discovery-matrix --suite all --backend auto", "python -m pytest -q -o addopts=''", "```", "", "- `matrix_results.json` / `manifest.json`：完整结果、配置、源码/数据哈希、预算与协议。", "- `real_e8.csv` / `real_e6.csv` / `real_e7.csv` / `real_candidates.csv`：真实嵌套对照与消融。", "- `synthetic_summary.csv` / `synthetic_results.json`：E1/E4–E8 合成对照。", "- `architecture.json` / `trace.jsonl` / `capability_assets.json`：角色轨迹、失败安全与模型工件哈希。", "- `coverage.json`：方案覆盖状态与证据范围。", "- `real_e6.csv`：人工资产与 A0 E3 资产分别记录；A6 消融采用同一 A0 资产。", "- `real_e7.csv` / `synthetic_summary.csv`：区间覆盖、错误更新率、错误输出占比、可用率与回退。", "", "历史 2.0 最终测试报告仍位于 `../UPGRADE_2_0_REPORT.md`，本轮不覆盖。", ""]
    path = output / "FULL_MATRIX_REPORT.md"; path.write_text("\n".join(lines), encoding="utf-8")
    return path
