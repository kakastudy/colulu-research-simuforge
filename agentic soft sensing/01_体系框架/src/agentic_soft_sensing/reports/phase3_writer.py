from pathlib import Path
from typing import Any

import numpy as np


METHOD_ORDER = ["M0_complete_oracle", "M1_median", "M2_knn", "M3_mice", "M4_fixed_subset", "M5_specialist", "M6_rules", "M7_agentic"]


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def _mean(rows: list[dict[str, Any]], field: str) -> float | None:
    values = [row[field] for row in rows if row.get(field) is not None]
    return float(np.mean(values)) if values else None


def write_phase3_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]
    lines = [
        "# Phase 3：Adaptation / E3 完成报告", "",
        "本阶段按初始方案实施受控缺失自适应实验。高炉仍是首个工业案例；人工缺失不等于真实传感器故障，不构成跨设备或跨工艺证据。", "",
        "## 实验设计", "",
        f"- 机制：MCAR、连续故障（{', '.join(map(str, cfg['continuous_window_hours']))} 小时窗口）、结构性缺失（3 个固定变量子集）、重要性驱动（高/中/低）、联合缺失（结构性 + 共享连续故障 + 随机）。",
        f"- 缺失比例：{', '.join(f'{r:.0%}' for r in cfg['missing_fractions'])}；随机种子：{', '.join(map(str, cfg['seeds']))}；标签延迟假设：{', '.join(map(str, cfg['release_lags_minutes']))} 分钟。",
        f"- 每个标签延迟场景 {result['scenario_count']} 个 scenario；共 {result['scenario_count'] * len(cfg['release_lags_minutes'])} 个 scenario，验证/测试分别评估。",
        f"- 共同目标样本：{result['common_target_rows']}；时间切分与 Phase 1 一致，训练/验证/测试不重叠。",
        "- 缺失单位为 27 个物理传感器组；同一传感器的 latest 与 6h mean 同时屏蔽。标签历史及时间元数据保持可用。",
        "- M0 为干净输入上界；M0_strict 单独报告完整模型在缺失输入下的拒绝行为。M5 为知道场景模式的专用模型；M6 固定规则；M7 为确定性能力规划器，不是 LLM。", "",
        "## 方法", "", "| 方法 | 定义 |", "|---|---|",
        "| M0 完整变量 | 干净输入上界；另报 M0_strict 在任何传感器缺失时拒绝 |",
        "| M1 Median | 全特征 Ridge + 训练中位数插补 |",
        "| M2 KNN | 训练参考集 512 行，5 邻居，距离加权，训练标准化 |",
        "| M3 MICE | 训练人工 15% 组缺失拟合链式条件模型；2 轮、8 邻居特征、单链后验采样 |",
        "| M4 固定子集 | 训练重要性 Top-8 传感器 + 保护特征；缺失时仍用训练中位数 |",
        "| M5 专用模型 | 每种缺失模式在训练集上模拟同模式后重新训练 Ridge |",
        "| M6 规则 | 行缺失率 ≤20% median；≤30% KNN；否则 MICE |",
        "| M7 能力规划 | 仅用观测缺失掩码与训练重要性；验证集校准动作、风险阈值和区间 |", "",
        "## 测试集：各缺失比例下的 scenario 平均 RMSE", "",
        "表中 M7 显示“强制输出 RMSE / 接受样本 RMSE”；覆盖率另列。M0 strict 的全样本 RMSE 不可用时用 `—`。", "",
        "| 标签延迟 | 比例 | M0 | M1 | M2 | M3 | M4 | M5 | M6 | M7 强制/接受 | M7 覆盖率 | M0 strict 覆盖率 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lag in cfg["release_lags_minutes"]:
        for ratio in cfg["missing_fractions"]:
            rows = [row for row in result["detail"] if row["release_lag_minutes"] == lag and row["split"] == "test" and row["ratio"] == ratio]
            values = []
            for method in METHOD_ORDER:
                subset = [row for row in rows if row["method"] == method]
                if method == "M7_agentic":
                    values.append(f"{_fmt(_mean(subset, 'all_rmse'))}/{_fmt(_mean(subset, 'accepted_rmse'))}")
                else:
                    values.append(_fmt(_mean(subset, "all_rmse")))
            m7 = [row for row in rows if row["method"] == "M7_agentic"]
            strict = [row for row in rows if row["method"] == "M0_strict"]
            lines.append(f"| {lag} min | {ratio:.0%} | " + " | ".join(values) + f" | {_fmt(_mean(m7, 'availability'))} | {_fmt(_mean(strict, 'availability'))} |")
    lines += ["", "## 关键分析", ""]
    for lag in cfg["release_lags_minutes"]:
        test = [row for row in result["detail"] if row["release_lag_minutes"] == lag and row["split"] == "test"]
        m1 = [row for row in test if row["method"] == "M1_median"]
        m2 = [row for row in test if row["method"] == "M2_knn"]
        m7 = [row for row in test if row["method"] == "M7_agentic"]
        m6 = [row for row in test if row["method"] == "M6_rules"]
        m1_rmse, m2_rmse, m7_rmse, m6_rmse = _mean(m1, "all_rmse"), _mean(m2, "all_rmse"), _mean(m7, "all_rmse"), _mean(m6, "all_rmse")
        if m1_rmse is not None and m7_rmse is not None:
            direction = "低于" if m7_rmse < m1_rmse else "高于或等于"
            lines.append(f"- 标签延迟 {lag} 分钟：M7 强制输出 scenario 平均 RMSE 为 {_fmt(m7_rmse)}，{direction} M1 的 {_fmt(m1_rmse)}；M6 为 {_fmt(m6_rmse)}。")
        lines.append(f"- 标签延迟 {lag} 分钟：M7 测试覆盖率 scenario 平均 {_fmt(_mean(m7, 'availability'))}，接受样本 RMSE {_fmt(_mean(m7, 'accepted_rmse'))}，不安全接受率 {_fmt(_mean(m7, 'unsafe_accept_rate'))}。")
        if m2_rmse is not None and m7_rmse is not None and abs(m2_rmse - m7_rmse) < 1e-12:
            lines.append(f"- 标签延迟 {lag} 分钟：M7 在验证集上选择 KNN 用于所有缺失状态，因此强制输出与固定 M2 完全相同；这不是 Agent 相对 KNN 的增益。")
        lines.append(f"- 标签延迟 {lag} 分钟：M7 的有效 RMSE（拒绝惩罚 {cfg['rejection_penalty']}）为 {_fmt(_mean(m7, 'effective_rmse'))}；若高于强制输出 RMSE，说明当前代价下拒绝并非必然更优。")
        lines.append(f"- 标签延迟 {lag} 分钟：M7 测试区间覆盖率 {_fmt(_mean(m7, 'interval_coverage'))}，目标置信度 {cfg['interval_confidence']:.0%}；验证集校准不保证漂移下覆盖。")
    lines += ["", "### 时间块 Bootstrap（7 天，200 次，测试集）", "", "| 标签延迟 | 方法 | 95% CI 下界 | 上界 |", "|---:|---|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for method in ("M1_median", "M2_knn", "M5_specialist", "M6_rules", "M7_agentic", "M7_agentic_accepted"):
            ci = result["block_bootstrap"][str(lag)][method]
            lines.append(f"| {lag} | {method} | {_fmt(ci['ci_low'])} | {_fmt(ci['ci_high'])} |")
    lines += ["", "### 失败案例（M7 强制输出相对 M1 最差，按模式聚合种子）", "", "| 标签延迟 | 场景模式 | M1 RMSE | M7 强制 RMSE | M7 接受 RMSE | 覆盖率 |", "|---:|---|---:|---:|---:|---:|"]
    failures = []
    for lag in cfg["release_lags_minutes"]:
        test = [row for row in result["detail"] if row["release_lag_minutes"] == lag and row["split"] == "test"]
        m1 = {row["scenario_id"]: row for row in test if row["method"] == "M1_median"}
        for row in test:
            if row["method"] == "M7_agentic" and row["all_rmse"] is not None:
                baseline = m1[row["scenario_id"]]["all_rmse"]
                failures.append((row["all_rmse"] - baseline, lag, row, baseline))
    grouped = {}
    for delta, lag, row, baseline in failures:
        pattern = row["scenario_id"].rsplit("_s", 1)[0]
        grouped.setdefault((lag, pattern), []).append((delta, row, baseline))
    aggregated = []
    for (lag, pattern), items in grouped.items():
        aggregated.append((float(np.mean([item[0] for item in items])), lag, pattern, float(np.mean([item[2] for item in items])), _mean([item[1] for item in items], "all_rmse"), _mean([item[1] for item in items], "accepted_rmse"), _mean([item[1] for item in items], "availability")))
    for delta, lag, pattern, baseline, forced, accepted, coverage in sorted(aggregated, key=lambda item: -item[0])[:8]:
        lines.append(f"| {lag} | {pattern} | {_fmt(baseline)} | {_fmt(forced)} | {_fmt(accepted)} | {_fmt(coverage)} |")
    lines += ["", "### 拒绝失败案例", ""]
    rejection_failures = []
    for lag in cfg["release_lags_minutes"]:
        test = [row for row in result["detail"] if row["release_lag_minutes"] == lag and row["split"] == "test" and row["method"] == "M7_agentic"]
        for row in test:
            if row["accepted_rmse"] is not None and row["availability"] < 1 and row["accepted_rmse"] > row["all_rmse"]:
                rejection_failures.append((row["accepted_rmse"] - row["all_rmse"], lag, row))
    if rejection_failures:
        seen = set()
        for delta, lag, row in sorted(rejection_failures, key=lambda item: -item[0]):
            pattern = row["scenario_id"].rsplit("_s", 1)[0]
            if (lag, pattern) in seen:
                continue
            seen.add((lag, pattern))
            lines.append(f"- 标签延迟 {lag} 分钟，{pattern}：拒绝后接受样本 RMSE {_fmt(row['accepted_rmse'])} 高于强制输出 {_fmt(row['all_rmse'])}，覆盖率 {_fmt(row['availability'])}；风险分数并非普遍可靠。")
            if len(seen) >= 3:
                break
    else:
        lines.append("- 当前测试中未观察到拒绝后接受样本 RMSE 高于强制输出的场景；仍不能外推到真实故障。")
    lines += [
        "", "## 风险–覆盖率与拒绝", "",
        f"- 误差容忍阈值：{cfg['error_tolerance']} Si 百分点；拒绝惩罚：{cfg['rejection_penalty']}（仅用于代价敏感分析，不是现场成本）。",
        f"- M7 的拒绝阈值在验证集按目标覆盖率 {cfg['rejection_target_coverage']:.0%} 预校准；测试集不参与阈值选择。",
        "- 风险分数由缺失比例、训练重要性 Top-5 缺失比例及候选动作预测分歧组成；拒绝不是用测试标签后验选择。",
        "- 风险–覆盖率曲线保存于 `e3_risk_coverage.csv`；聚合曲线见 `e3_risk_coverage_summary.csv`。M1 与 M7 使用同一风险分数，便于比较拒绝是否改善接受样本风险。",
        "- M7 的执行耗时包含所有候选动作的计算（用于分歧风险），不是只计最终 KNN 的耗时；M5 的专用模型训练耗时单独记录。",
        "- 预测区间为验证集残差分位数；M7 按状态校准，样本不足时回退全局。它不是漂移下的形式化 conformal 保证。", "",
        "## 证据边界与下一步", "",
        "- H3：M7 在当前验证集选择了固定 KNN，测试上优于 M1/M6，但与 M2 完全相同；不能声称 Agent 相对强固定插补基线的增益。后续需更多时间块与策略分歧场景。",
        "- H4：拒绝降低了部分场景的接受样本风险，但有效 RMSE 受拒绝惩罚影响，且存在拒绝后风险反升案例；不能据此宣称拒绝普遍更安全。",
        "- H3/H4 只能基于当前单一时间切分与受控人工缺失作初步判断；后续需多时间块、真实故障标签或专家标注。",
        "- M5 拥有场景模式知识，是强对照，不等于可部署的实时策略。",
        "- M7 不使用 LLM；不能据此声称 LLM Agent 增益。",
        "- 真实传感器故障、跨设备/跨工艺验证、智能诊断和生命周期闭环仍未完成。",
        "- 下一阶段：Phase 4 / E4，实施特征智能、模型诊断、不确定性和算子智能，并建立独立诊断基准。", "",
        "## 产物", "",
        "- `e3_results.json`：完整配置、切分、重要性、策略、区间、明细与汇总。",
        "- `e3_detail.csv` / `e3_summary.csv`：场景级与聚合指标。",
        "- `e3_risk_coverage.csv` / `e3_risk_coverage_summary.csv`：场景级与聚合风险–覆盖率曲线。",
        "- `e3_block_bootstrap.json`：7 天时间块 Bootstrap 95% 区间。",
        "- `e3_policy.json` / `e3_importance.json`：验证集策略与训练重要性。",
        "- `e3_test_predictions.csv.gz`：逐行测试预测、风险、动作与拒绝决策。",
        "- `run_manifest.json` / `trace.jsonl` / `run.log`：复现与审计。",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
