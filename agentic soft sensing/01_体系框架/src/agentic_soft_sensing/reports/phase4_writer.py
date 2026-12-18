from pathlib import Path
from typing import Any


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def write_phase4_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]
    lines = [
        "# Phase 4：Intelligence / E4 完成报告", "",
        "本阶段按初始方案实施特征智能、诊断、不确定性和算子智能。诊断异常为已知受控干预，不是现场故障标签；高炉仍为单设备案例。", "",
        "## 实验设计", "",
        f"- 标签延迟假设：{', '.join(map(str, cfg['release_lags_minutes']))} 分钟；种子：{', '.join(map(str, cfg['seeds']))}。",
        f"- 诊断事件：{', '.join(cfg['diagnosis_event_types'])}；每事件 {cfg['diagnosis_event_length_rows']} 行；验证/测试分别注入，事件位置由种子控制且不重叠。",
        "- 诊断残差只使用在 forecast origin 之前已发布的历史标签；不使用当前或未来目标标签。",
        "- D0 无诊断、D1 单一 z-score、D2 规则组合、D3 确定性 Agent + 持续性/证据验证。字面 LLM 如显式启用，仅用于算子选择，不替代 D3 诊断。", "",
        "## Feature Intelligence", "",
        "| 标签延迟 | 块间平均 Spearman | Top-k 平均 Jaccard | 稳定 Top-8 |", "|---:|---:|---:|---|",
    ]
    for lag in cfg["release_lags_minutes"]:
        fi = result["feature_intelligence"][str(lag)]
        lines.append(f"| {lag} | {_fmt(fi['mean_spearman'])} | {_fmt(fi['mean_topk_jaccard'])} | {', '.join(fi['stable_order'][:cfg['feature_top_k']])} |")
    lines += ["", "### 下游特征选择（测试 RMSE）", "", "| 标签延迟 | 全特征 | 稳定 Top-k | 全训练 Top-k | 随机 Top-k | 标签历史 |", "|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        rows = {row["selection"]: row for row in result["feature_intelligence"][str(lag)]["downstream"]}
        lines.append(f"| {lag} | " + " | ".join(_fmt(rows[name]["test"]["rmse"]) for name in ("all", "stable_topk", "full_topk", "random_topk", "label_history")) + " |")
    lines += ["", "## Model Diagnosis（测试集，种子平均）", "", "| 标签延迟 | 方法 | Precision | Recall | F1 | 类型准确率 | 正确类型事件率 | 正确类型延迟（行） |", "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for method in ("D0_none", "D1_zscore", "D2_rules", "D3_agent_verified"):
            row = next(item for item in result["diagnosis_summary"] if item["release_lag_minutes"] == lag and item["split"] == "test" and item["method"] == method)
            lines.append(f"| {lag} | {method} | {_fmt(row['precision_mean'])} | {_fmt(row['recall_mean'])} | {_fmt(row['f1_mean'])} | {_fmt(row['type_accuracy_on_anomaly_mean'])} | {_fmt(row['correct_type_event_rate_mean'])} | {_fmt(row['mean_correct_type_delay_rows_mean'])} |")
    lines += ["", "### 事件类型延迟（D3，测试集，正确类型检测）", "", "| 标签延迟 | 事件 | 正确类型事件率 | 平均延迟（行） |", "|---:|---|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for event_type in cfg["diagnosis_event_types"]:
            rows = [row for row in result["diagnosis_events"] if row["release_lag_minutes"] == lag and row["split"] == "test" and row["method"] == "D3_agent_verified" and row["type"] == event_type]
            rate = sum(row["correct_type"] for row in rows) / len(rows)
            delays = [row["correct_type_delay_rows"] for row in rows if row["correct_type_delay_rows"] is not None]
            delay = sum(delays) / len(delays) if delays else None
            lines.append(f"| {lag} | {event_type} | {_fmt(rate)} | {_fmt(delay)} |")
    lines += ["", "## Uncertainty（测试集，种子平均）", "", "| 标签延迟 | 场景 | 方法 | RMSE | 覆盖率 | 平均宽度 | Brier | ECE |", "|---:|---|---|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for scenario in ("clean", "stress"):
            for method in ("U0_point", "U1_global", "U2_state", "U3_ensemble"):
                row = next(item for item in result["uncertainty_summary"] if item["release_lag_minutes"] == lag and item["split"] == "test" and item["scenario"] == scenario and item["method"] == method)
                lines.append(f"| {lag} | {scenario} | {method} | {_fmt(row['rmse_mean'])} | {_fmt(row['coverage_mean'])} | {_fmt(row['mean_width_mean'])} | {_fmt(row['brier_mean'])} | {_fmt(row['ece_mean'])} |")
    lines += ["", "## Operator Intelligence", "", "| 方法 | 选择正确率 | 期望算子检索率 | 依赖完整率 | 非法调用率 | 平均工具调用 |", "|---|---:|---:|---:|---:|---:|"]
    for row in result["operators"]["summary"]:
        lines.append(f"| {row['method']} | {_fmt(row['selection_correct_rate'])} | {_fmt(row['expected_operator_retrieval_rate'])} | {_fmt(row['dependency_complete_rate'])} | {_fmt(row['invalid_tool_call_rate'])} | {_fmt(row['mean_tool_calls'])} |")
    literal = result["operators"].get("llm", {}).get("literal_comparison", [])
    if literal:
        summary = result["operators"]["llm"]["summary"]
        lines += ["", f"字面 LLM 算子对照：{summary['completed']}/{summary['tasks']} 完成，计划正确 {summary['plan_correct']}/{summary['tasks']}；仅为合成算子任务，不是诊断/迁移/生命周期收益证据。", ""]
    lines += ["", "## 证据边界与失败案例", ""]
    for lag in cfg["release_lags_minutes"]:
        d1 = next(item for item in result["diagnosis_summary"] if item["release_lag_minutes"] == lag and item["split"] == "test" and item["method"] == "D1_zscore")
        d2 = next(item for item in result["diagnosis_summary"] if item["release_lag_minutes"] == lag and item["split"] == "test" and item["method"] == "D2_rules")
        d3 = next(item for item in result["diagnosis_summary"] if item["release_lag_minutes"] == lag and item["split"] == "test" and item["method"] == "D3_agent_verified")
        comparison = "略高于" if d3['f1_mean'] > max(d1['f1_mean'], d2['f1_mean']) else "未同时高于"
        lines.append(f"- 标签延迟 {lag} 分钟：D3 F1 {_fmt(d3['f1_mean'])}，D2 {_fmt(d2['f1_mean'])}，D1 {_fmt(d1['f1_mean'])}；D3 {comparison} 两个基线，差异较小，需多时间块与统计检验。")
        lines.append(f"- 标签延迟 {lag} 分钟：正确类型事件率 D1 {_fmt(d1['correct_type_event_rate_mean'])}、D2 {_fmt(d2['correct_type_event_rate_mean'])}、D3 {_fmt(d3['correct_type_event_rate_mean'])}；事件前已有同类告警不计为新检测。")
    lines += [
        "- 诊断类型、事件位置和干预幅度均为受控生成；不代表真实故障频率或专家诊断正确率。",
        "- 随机 Top-k 在当前测试切分上可能优于稳定/全训练 Top-k；这是特征重要性不稳定和单切分选择噪声的失败案例。",
        "- O2 规则与 O3 Agent 在当前 8 个算子任务上相同；不能据此声称 Agent 相对规则的增益。", 
        "- 目标偏移事件通过人工修改标签生成，仅用于残差诊断基准；不是现场概念漂移证据。其检测延迟接近事件窗口末尾，说明因果残差监控对早期概念变化不敏感。", 
        "- U1/U2/U3 区间均由验证集校准；时间漂移下不保证名义覆盖。",
        "- U3 为扩展窗口 Ridge 集合，不是贝叶斯后验或形式化概率模型。",
        f"- LLM 对照状态：{result['llm']['status']}；仅在显式注入客户端时运行，不能据此声称 H5 的普遍 LLM 增益。",
        "- H6 仅获得初步的诊断/不确定性/算子选择证据；仍需真实异常、专家审核与生命周期成本。", "",
        "## 产物", "",
        "- `e4_results.json`：完整 E4 结果与配置。",
        "- `e4_feature_stability.csv` / `e4_feature_downstream.csv`：特征稳定性与下游选择。",
        "- `e4_diagnosis_detail.csv` / `e4_diagnosis_events.csv` / `e4_diagnosis_predictions.csv.gz`：诊断指标、事件延迟与逐行证据。",
        "- `e4_uncertainty_detail.csv` / `e4_uncertainty_summary.csv`：区间、Brier、ECE。",
        "- `e4_operator_results.csv` / `e4_operator_summary.csv`：算子选择与依赖完整性。",
        "- `run_manifest.json` / `trace.jsonl` / `run.log`：复现与审计。", "",
        "## 下一步", "", "Phase 5 / E5：漂移检测、影子评估、候选准入、版本发布、监控与回退。",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
