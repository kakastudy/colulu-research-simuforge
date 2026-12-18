"""2.0 Markdown report and offline figures; no historical reports are modified."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _fmt(value, digits=4):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "—"
    return f"{value:.{digits}f}" if isinstance(value, (float, int, np.floating)) else str(value)


def _mean(value: dict[str, Any] | None) -> float | None:
    return value.get("mean") if isinstance(value, dict) else None


def _framework(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="380" viewBox="0 0 1200 380">
<rect width="1200" height="380" fill="#ffffff"/><style>text{font-family:DejaVu Sans,Arial,sans-serif}.n{fill:#0f172a;font-size:17px;font-weight:700}.s{fill:#475569;font-size:12px}.h{fill:#0f172a;font-size:23px;font-weight:700}</style>
<text x="35" y="40" class="h">Agentic Soft Sensing 2.0: discovery and safe evolution</text>
<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#64748b"/></marker></defs>
<rect x="35" y="85" width="190" height="82" rx="12" fill="#e0f2fe" stroke="#0284c7"/><text x="50" y="115" class="n">Task / Data</text><text x="50" y="140" class="s">schema, units, time, labels</text>
<rect x="255" y="85" width="210" height="82" rx="12" fill="#ede9fe" stroke="#7c3aed"/><text x="270" y="115" class="n">Predictability</text><text x="270" y="140" class="s">quality, lag, residual, gaps</text>
<rect x="495" y="85" width="210" height="82" rx="12" fill="#dcfce7" stroke="#16a34a"/><text x="510" y="115" class="n">Feature / Model</text><text x="510" y="140" class="s">hypotheses, operators, search</text>
<rect x="735" y="85" width="210" height="82" rx="12" fill="#ffedd5" stroke="#ea580c"/><text x="750" y="115" class="n">Capability Asset</text><text x="750" y="140" class="s">observation + feature + model</text>
<rect x="975" y="85" width="190" height="82" rx="12" fill="#fee2e2" stroke="#dc2626"/><text x="990" y="115" class="n">Independent Gate</text><text x="990" y="140" class="s">test, shadow, keep / reject</text>
<path d="M225 126 H255 M465 126 H495 M705 126 H735 M945 126 H975" stroke="#64748b" stroke-width="2" marker-end="url(#a)"/>
<rect x="255" y="225" width="210" height="82" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="270" y="255" class="n">Process Knowledge</text><text x="270" y="280" class="s">semantics, constraints, graybox</text>
<rect x="495" y="225" width="210" height="82" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="510" y="255" class="n">Adaptation</text><text x="510" y="280" class="s">direct to reconstruct / reject</text>
<rect x="735" y="225" width="210" height="82" rx="12" fill="#f1f5f9" stroke="#475569"/><text x="750" y="255" class="n">Runtime</text><text x="750" y="280" class="s">drift, routing, causal rollback</text>
<path d="M360 167 V225 M600 167 V225 M840 167 V225 M945 266 H975 V167" stroke="#64748b" stroke-width="2" marker-end="url(#a)" fill="none"/>
<text x="35" y="350" class="s">Orchestrator proposes and budgets; deterministic tools compute; the independent validator cannot be disabled by the planner.</text>
</svg>'''
    path.write_text(svg, encoding="utf-8")


def _figures(output: Path, result: dict[str, Any]) -> list[str]:
    paths = []
    _framework(output / "figures" / "framework.svg"); paths.append("figures/framework.svg")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return paths
    real = result.get("real")
    if real and real.get("rows"):
        fig, ax = plt.subplots(figsize=(8.5, 4.5))
        lags = [r["release_lag_minutes"] for r in real["rows"]]
        x = np.arange(len(lags)); width = .18
        fixed = {r["release_lag_minutes"]: r.get("rmse") for r in real.get("test", []) if r["candidate_id"] == "fixed_pls"}
        for i, name in enumerate(("manual", "auto", "agent")):
            values = [_mean(r["strategies"][name].get("test_rmse")) if r["test_evaluated"] else _mean(r["strategies"][name].get("validation_rmse")) for r in real["rows"]]
            ax.bar(x + (i - 1) * width, values, width, label=name)
        baseline = [fixed.get(lag) if real["rows"][i]["test_evaluated"] else next((c["validation_rmse"] for c in real["candidates"] if c["release_lag_minutes"] == lag and c["candidate_id"] == "fixed_pls"), None) for i, lag in enumerate(lags)]
        ax.plot(x, baseline, "k--", marker="o", label="fixed PLS")
        ax.set_xticks(x, [f"{lag} min" for lag in lags]); ax.set_ylabel("RMSE (Si percentage points)"); ax.set_title("2.0 frozen strategy comparison" + (" (validation only)" if real.get("dev_only") else " (independent test)")); ax.legend(loc="upper center", bbox_to_anchor=(.5, -.15), ncol=4); ax.grid(axis="y", alpha=.2); fig.tight_layout(rect=(0,.08,1,1)); fig.savefig(output / "figures" / "real_comparison.png", dpi=180); plt.close(fig); paths.append("figures/real_comparison.png")
    synthetic = result.get("synthetic")
    if synthetic and synthetic.get("E1"):
        rows = synthetic["E1"]["rows"]
        scenarios = list(dict.fromkeys(r["scenario"] for r in rows))
        accuracy = [np.mean([r["correct"] for r in rows if r["scenario"] == s]) for s in scenarios]
        fig, ax = plt.subplots(figsize=(9, 4.5)); ax.barh(scenarios, accuracy, color="#0f766e"); ax.set_xlim(0, 1.05); ax.set_xlabel("Primary-cause accuracy"); ax.set_title("E1 known-truth simulation (holdout seeds)"); ax.grid(axis="x", alpha=.2); fig.tight_layout(); fig.savefig(output / "figures" / "synthetic_diagnosis.png", dpi=180); plt.close(fig); paths.append("figures/synthetic_diagnosis.png")
    return paths


def _real_comparison(real: dict[str, Any]) -> str:
    if not real.get("rows"):
        return "本次未运行真实实验。"
    if real.get("dev_only"):
        return "**开发模式：**未访问真实最终测试；图中与表中策略对照仅使用验证集，不能据此声称独立收益。"
    parts = []
    test = {(r["release_lag_minutes"], r["candidate_id"]): r for r in real.get("test", [])}
    for row in real["rows"]:
        if not row.get("test_evaluated"):
            continue
        lag = row["release_lag_minutes"]; strategies = row["strategies"]; agent = strategies["agent"]
        fixed = test.get((lag, "fixed_pls"), {}); agent_rmse = _mean(agent.get("test_rmse")); agent_r2 = _mean(agent.get("test_r2"))
        if agent_rmse is None or not fixed:
            continue
        detail = f"{lag} 分钟 Agent 测试 RMSE {_fmt(agent_rmse)}、R² {_fmt(agent_r2)}；固定 PLS {_fmt(fixed.get('rmse'))}/{_fmt(fixed.get('r2'))}"
        if agent_rmse < fixed["rmse"]:
            detail += "，Agent 优于固定 PLS"
        elif agent_rmse > fixed["rmse"]:
            detail += "，Agent 劣于固定 PLS"
        else:
            detail += "，Agent 与固定 PLS 并列"
        comparators = [(name, _mean(strategies[name].get("test_rmse"))) for name in ("manual", "auto") if _mean(strategies[name].get("test_rmse")) is not None]
        if comparators:
            best_name, best_rmse = min(comparators, key=lambda item: item[1])
            tied = [name for name, value in comparators if abs(value - best_rmse) < 1e-12]
            names = "手工/AutoML 风格" if len(tied) == 2 else ("手工" if best_name == "manual" else "AutoML 风格")
            if best_rmse < agent_rmse:
                detail += f"，但{names}对照更优（{_fmt(best_rmse)}）"
            elif best_rmse == agent_rmse:
                detail += f"，与{names}对照并列（{_fmt(best_rmse)}）"
        if agent["selected_id"] == row.get("fixed_best_id"):
            detail += f"；验证集最强固定基线为 `{row['fixed_best_id']}`，研发门控保持该基线"
        parts.append(detail)
    if not parts:
        return "未获得可汇总的冻结测试对照。"
    return "**正负结果必须一起读：**" + "。".join(parts) + "。这是当前时间外切分的结果；验证/测试分布不稳定时不据测试反向重选，也不声称普遍收益。"


def _process_comparison(real: dict[str, Any]) -> str:
    candidates = {(r["release_lag_minutes"], r["candidate_id"]): r.get("validation_rmse") for r in real.get("candidates", [])}
    pairs = [(lag, candidates.get((lag, "feature_base_ridge10")), candidates.get((lag, "feature_process_ridge10"))) for lag in (r["release_lag_minutes"] for r in real.get("rows", []))]
    available = [(lag, base, process) for lag, base, process in pairs if base is not None and process is not None]
    if not available:
        return "真实工艺特征对照尚未提供可比较的验证值；工艺关联不能解释为因果。"
    result = "真实工艺特征组在固定 Ridge 下未优于基础特征" if all(process >= base for _, base, process in available) else "真实工艺特征组在固定 Ridge 下与基础特征的对照因延迟而异"
    balances = []
    for asset in real.get("assets", []):
        for relation in asset.get("process_knowledge", {}).get("relations", []):
            if relation.get("id") == "pressure_balance":
                balances.append(relation)
    if balances:
        b = balances[0]
        result += f"；压力平衡残差有效行 {_fmt(b.get('finite_rows'), 0)}，中位绝对残差 {_fmt(b.get('median_abs_residual'))}，超阈值率 {_fmt(b.get('violation_rate'))}"
    return result + "。这不证明工艺特征能提高预测或已验证工业因果。"


def write_report(output: Path, result: dict[str, Any]) -> Path:
    output.mkdir(parents=True, exist_ok=True); figures = _figures(output, result)
    real = result.get("real"); synthetic = result.get("synthetic"); cfg = result.get("config", {}); manifest = result.get("manifest", {})
    real_image = "![真实策略对照](figures/real_comparison.png)" if "figures/real_comparison.png" in figures else "真实策略图未生成（可安装 `.[visualization]`）。"
    e1_image = "![E1 已知真值诊断](figures/synthetic_diagnosis.png)" if "figures/synthetic_diagnosis.png" in figures else "E1 图未生成（可安装 `.[visualization]`）。"
    lines = ["# Agentic Soft Sensing 2.0：初始模型研发与安全演进升级报告", "", "> 研究版升级，不是生产部署结论。历史 E4/E6、P3、v2、原研究审查及博客不覆盖。", "", f"- 运行时间：`{manifest.get('run_id', '—')}`", f"- 实验套件：`{manifest.get('suite', '—')}`；编排后端：`{manifest.get('backend', '—')}`（真实运行实际：`{(real or {}).get('rows', [{}])[0].get('backend', 'not_run') if (real or {}).get('rows') else 'not_run'}`）；开发模式：`{manifest.get('dev_only', False)}`", f"- 升级方案 SHA-256：`{manifest.get('plan', {}).get('sha256', '—')}`", "- 真实数据：Mendeley 单资产；0/120 分钟标签延迟为显式假设；ZJU 未训练、未合并。", "- 默认不调用外部 LLM；LangGraph 只负责本地状态图编排。2.0 E1–E8 与历史 E1–E6 定义不同；历史 E1 是检索，E2 时间迁移，E3 缺失，E4 诊断，E5 生命周期，E6 消融。", "", "## 1. 框架与方法", "", "![2.0 框架](figures/framework.svg)", "", "2.0 将研究对象从模型管理扩展为“软测量能力自主发现、构建、迁移与演进”。核心流程为：任务定义 → 可预测性诊断 → 特征/模型发现 → 能力资产 → 环境适配 → 运行监控与演进 → 独立验证。规划器只提议白名单假设与预算，数值计算由确定性工具执行，独立验证器不能由规划器关闭。", "", "| 模块 | 本轮实现 | 证据边界 |", "|---|---|---|", "| Predictability Discovery | 训练/验证数据质量、残差时序、动态关联、已知真值仿真 | 关联不是因果；真实低精度原因不等于已证实 |", "| Feature / Model Discovery | 因果时滞、滚窗、差分、标签历史、工艺假设；Ridge/PLS/树模型有界搜索 | 只用训练/验证选择；测试不参与研发 |", "| Process Knowledge | 压力平衡、温度组、气体/氧气比率；版本化算子与约束 | 关系来自数据字典或假设，未验证工业因果 |", "| Capability Asset | Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence | 单资产能力包；不代表跨设备泛化 |", "| Adaptation / Runtime | 分层迁移决策、受控漂移、因果回退与门控仿真 | 仅合成/受控；不是现场安全证据 |", "", "## 2. 实验矩阵与执行状态", "", "| 实验 | 本轮执行 | 状态与边界 |", "|---|---|---|", "| E1 可预测性诊断 | 真实训练/验证诊断；8 类已知真值仿真 | 已执行；仿真准确率不外推到真实故障 |", "| E2 自主特征发现 | 真实原始/人工/自动/假设驱动特征对照 | 已执行；训练相关性用于排序，验证选择 |", "| E3 自主模型研发 | 固定 PLS/Ridge/Persistence/RF；手工、AutoML 风格有界搜索、Agent 假设驱动 | 已执行；不声称外部 AutoML 或字面 LLM 优势 |", "| E4 工艺知识融合 | 已知方程仿真：原始、数据滞后、工艺特征、灰箱；真实工艺特征对照 | 已执行；灰箱仿真是已知真值参考 |", "| E5 多阶段与突变 | 合成漂移/恢复与事件检测 | 已执行；未见真实工况/跨设备未验证 |", "| E6 能力迁移 | 合成契约层分层决策、缺失插补、目标偏移适配 | 已执行；不等于跨设备或跨工艺迁移 |", "| E7 长期运行与安全演进 | 合成延迟标签、在线残差、门控与因果回退 | 已执行；不代表生产部署安全 |", "| E8 Agent 贡献消融 | 合成诊断/特征/模型搜索/固定规则对照 | 已执行；固定规则可并列，不能归因于 LLM |", ""]
    if real:
        lines += ["## 3. 真实高炉：E1–E3", "", "### 3.1 固定基线与策略选择", "", "| 标签延迟 | 固定 PLS 验证 RMSE | 固定 PLS 测试 RMSE | 最强固定基线 | 最强固定验证/测试 RMSE | Agent 选择 | Agent 验证 RMSE | Agent 测试 RMSE | 测试 Δ vs PLS | 独立门控 |", "|---:|---:|---:|---|---|---|---:|---:|---:|---|"]
        for row in real["rows"]:
            lag = row["release_lag_minutes"]; fixed = next((r for r in real["candidates"] if r["release_lag_minutes"] == lag and r["candidate_id"] == "fixed_pls"), {})
            fixed_test = next((r for r in real.get("test", []) if r["release_lag_minutes"] == lag and r["candidate_id"] == "fixed_pls"), {})
            strongest = next((r for r in real["candidates"] if r["release_lag_minutes"] == lag and r["candidate_id"] == row.get("fixed_best_id")), {})
            strongest_test = next((r for r in real.get("test", []) if r["release_lag_minutes"] == lag and r["candidate_id"] == row.get("fixed_best_id")), {})
            agent = row["strategies"]["agent"]
            lines.append(f"| {lag} 分钟 | {_fmt(fixed.get('validation_rmse'))} | {_fmt(fixed_test.get('rmse'))} | `{row.get('fixed_best_id', '—')}` | {_fmt(strongest.get('validation_rmse'))} / {_fmt(strongest_test.get('rmse'))} | `{agent['selected_id']}` | {_fmt(_mean(agent.get('validation_rmse')))} | {_fmt(_mean(agent.get('test_rmse')))} | {_fmt(agent.get('test_delta_vs_fixed_pls'))} | `{row['gate']['decision']}` |")
        lines += ["", "### 3.2 E2 特征发现与 E3 模型研发", "", "| 标签延迟 | E2 最佳特征集 | 特征数 | E2 验证/测试 RMSE | 手工策略 | AutoML 风格策略 | Agent 策略 |", "|---:|---|---:|---|---|---|---|"]
        for row in real["rows"]:
            feature = row["feature_winner"]
            lines.append(f"| {row['release_lag_minutes']} 分钟 | `{feature['selected_id']}` | {feature['feature_count']} | {_fmt(_mean(feature.get('validation_rmse')))} / {_fmt(_mean(feature.get('test_rmse')))} | `{row['strategies']['manual']['selected_id']}` | `{row['strategies']['auto']['selected_id']}` | `{row['strategies']['agent']['selected_id']}` |")
        lines += ["", real_image, "", _real_comparison(real), "", "固定 PLS 为历史 70/15/15 协议参考；研发门控同时与验证集上最强的固定基线比较，若改善不足 0.5% 则保持该固定基线。新模型只用训练集拟合，验证集选择，最终测试只评价冻结候选。AutoML 风格指本项目内的有界 scikit-learn 搜索，不是外部 AutoML 产品。Agent 为确定性假设驱动；未运行字面 LLM 时，不能把任何差异归因于 LLM。", "", "### 3.3 可预测性诊断（训练/验证）", "", "| 标签延迟 | 残差 lag1 自相关 | 主要假设 | 质量告警 |", "|---:|---:|---|---|"]
        for item in real["diagnostics"]:
            hypotheses = ", ".join(h["id"] for h in item.get("hypotheses", []))
            warnings = ", ".join(item.get("warnings", [])) or "无"
            lines.append(f"| {item['release_lag_minutes']} 分钟 | {_fmt(item.get('residual', {}).get('autocorrelation', {}).get('1'))} | {hypotheses} | {warnings} |")
        lines += ["", "诊断使用训练/验证证据，不读取最终测试标签。残差自相关、特征关联和工艺关系只形成可检验假设；不能据此断言工业低精度的唯一原因。" + _process_comparison(real), ""]
    if synthetic:
        lines += ["## 4. 已知真值与受控仿真", "", f"E1 共 {synthetic['E1']['summary']['n']} 次（holdout 种子 {'/'.join(map(str, synthetic.get('seeds', [])))}）：主要原因准确率 {_fmt(synthetic['E1']['summary']['accuracy'])}，原因召回 {_fmt(synthetic['E1']['summary']['cause_recall'])}，误报率 {_fmt(synthetic['E1']['summary']['false_positive_rate'])}。这些指标只适用于本项目定义的已知扰动。", "", e1_image, "", "| E1 场景 | 主要原因准确率 | 基线测试 RMSE | 干预测试 RMSE |", "|---|---:|---:|---:|"]
        for scenario in dict.fromkeys(r["scenario"] for r in synthetic["E1"]["rows"]):
            subset = [r for r in synthetic["E1"]["rows"] if r["scenario"] == scenario]
            lines.append(f"| `{scenario}` | {_fmt(np.mean([r['correct'] for r in subset]))} | {_fmt(np.mean([r['baseline']['test']['rmse'] for r in subset]))} | {_fmt(np.mean([r['intervention']['test']['rmse'] for r in subset]))} |")
        e4 = synthetic["E4"]["rows"]
        lines += ["", "### 4.1 E4 工艺知识融合", "", "| 方法 | 测试 RMSE（均值） | 解释 |", "|---|---:|---|", f"| 原始当前变量 | {_fmt(np.mean([r['raw_current']['test']['rmse'] for r in e4]))} | 不含已知滞后 |", f"| 数据驱动滞后 | {_fmt(np.mean([r['data_lag']['test']['rmse'] for r in e4]))} | 线性模型可自行学习滞后关系 |", f"| 工艺关系特征 | {_fmt(np.mean([r['process_feature']['test']['rmse'] for r in e4]))} | 已知 x1+x2 关系 |", f"| 灰箱已知方程 | {_fmt(np.mean([r['graybox_known_equation']['test']['rmse'] for r in e4]))} | 仿真 oracle，不是工业机理验证 |", "", "### 4.2 E5/E7 动态运行与安全回退", "", "| 方法 | RMSE 均值 | 事件 F1 | 检测延迟（行） | 回退成功 |", "|---|---:|---:|---:|---:|"]
        runtime = synthetic["E5_E7"]
        for name, key in (("静态", "static"), ("在线残差", "online_residual"), ("门控", "gated")):
            lines.append(f"| {name} | {_fmt(np.mean([r['metrics'][key]['rmse'] for r in runtime]))} | {_fmt(np.mean([r['event']['f1'] for r in runtime])) if key == 'gated' else '—'} | {_fmt(np.mean([r['event']['detection_delay_rows'] for r in runtime])) if key == 'gated' else '—'} | {str(sum(r['event']['rollback_success'] for r in runtime)) + '/' + str(len(runtime)) if key == 'gated' else '—'} |")
        routing = synthetic.get("E5_routing", [])
        if routing:
            lines += ["", "| E5 路由方法 | 测试 RMSE 均值 | 说明 |", "|---|---:|---|", f"| 全局模型 | {_fmt(np.mean([r['metrics']['global']['rmse'] for r in routing]))} | 单一模型 |", f"| 固定多模型 oracle | {_fmt(np.mean([r['metrics']['fixed_multimodel_oracle']['rmse'] for r in routing]))} | 使用已知仿真工况 |", f"| 动态路由 | {_fmt(np.mean([r['metrics']['dynamic_router']['rmse'] for r in routing]))} | 可观测合成状态信号，非现场工况标签 |", "", "在线残差与门控是不同目标的对照；门控的价值是受控回退路径，不是普遍预测精度优势。", ""]
        lines += ["### 4.3 E6 迁移层级与 E8 消融", "", "E6 在合成契约上验证 Direct Transfer、Input Adaptation、Feature Reconstruction、Model Adaptation、Model Reconstruction 与拒绝路径；跨设备授权缺失时拒绝。E8 比较完整确定性 Agent、固定规则、无诊断、无特征发现、无模型搜索、无工艺知识、无迁移规划、无验证器和无 Agent；固定规则并列时不能归因于 Agent 或 LLM。", "", "| E6 场景 | 动作 |", "|---|---|"]
        for row in synthetic["E6"][0]["decisions"]:
            lines.append(f"| `{row['scenario']}` | `{row['action']}` |")
        transfer = synthetic["E6"]; lines += ["", "| E6 方法 | 测试 RMSE 均值 |", "|---|---:|", f"| 直传 | {_fmt(np.mean([r['metrics']['direct']['rmse'] for r in transfer]))} |", f"| 缺失插补 | {_fmt(np.mean([r['metrics']['input_imputation']['rmse'] for r in transfer]))} |", f"| 偏移直传 | {_fmt(np.mean([r['metrics']['shift_direct']['rmse'] for r in transfer]))} |", f"| 偏移适配 | {_fmt(np.mean([r['metrics']['shift_adapted']['rmse'] for r in transfer]))} |", f"| 从头训练 | {_fmt(np.mean([r['metrics']['shift_scratch']['rmse'] for r in transfer]))} |", "", "| E8 变体 | 测试 RMSE 均值 |", "|---|---:|"]
        for key in ("A0_full_agent", "A1_no_diagnosis", "A2_no_feature_discovery", "A3_no_model_search", "A4_no_process_knowledge", "A4_full_process_knowledge", "A6_no_transfer_planning", "A6_full_transfer_planning", "A8_fixed_rules", "A9_no_agent"):
            if key in synthetic["E8"]["rows"][0]:
                lines.append(f"| `{key}` | {_fmt(np.mean([r[key]['test']['rmse'] for r in synthetic['E8']['rows']]))} |")
        lines += ["", "A4 的无/有工艺知识比较来自独立的已知方程场景；均值略有改善不代表每个种子都改善，不能据此声称工业因果。A6 的无/有迁移规划比较来自受控目标偏移。A5 无验证器仅在沙箱中注入越界候选：完整门控拒绝，绕过门控会产生不安全动作；该变体不允许部署。", ""]
    lines += ["## 5. 证据边界与下一步", "", "- 真实结果只覆盖 Mendeley 单资产时间外切分；不证明跨设备、跨工艺、现场安全或 LLM 收益。", "- 0/120 分钟标签延迟是显式假设，不是现场发布时间；ZJU 仍未训练或合并。", "- 真实候选只在验证集选择；最终测试只评价冻结候选。重复种子不等于独立设备。", "- 初始模型研发验收未达成：当前 Agent 未证明优于手工/AutoML 风格对照，也未证明等性能更低成本；这不排除 0 分钟相对历史 PLS 的局部改善。", "- 独立门控在研发阶段最多给出 `shadow_only`；未授权生产部署。", "- 下一步优先补独立时间段/外部资产、真实故障与专家标签、真实审批、运行资源与长期回退证据。", "", "## 6. 复现与产物", "", "```bash", "python run.py discovery --suite all --backend auto", "python run.py discovery --suite real --dev-only --backend local --output /home/user/.cache/agentic_soft_sensing/discovery_real_dev", "python run.py discovery --suite synthetic --backend langgraph --output /home/user/.cache/agentic_soft_sensing/discovery_synthetic_dev", "python -m pytest -q -o addopts=''", "```", "", "- `candidates.csv`：训练/验证候选与预算；测试列只对冻结候选填写。", "- `test_metrics.csv` / `test_predictions.csv.gz`：独立测试指标与逐行预测。", "- `diagnostics.json` / `feature_registry.json` / `capability_assets.json`：诊断、版本化算子、能力包。", "- `simulation_results.json`：E1/E4–E8 合成与受控结果。", "- `trace.jsonl` / `manifest.json`：角色轨迹、数据/源码哈希、环境与协议。", "- `validation_audit.json`（若存在）：冻结测试候选、实际后端、PLS 复现与模型工件哈希的额外核查。", "", "历史报告保留；本轮新增 `reports/upgrade_2_0/`，不覆盖旧证据。", ""]
    path = output / "UPGRADE_2_0_REPORT.md"; path.write_text("\n".join(lines), encoding="utf-8")
    return path
