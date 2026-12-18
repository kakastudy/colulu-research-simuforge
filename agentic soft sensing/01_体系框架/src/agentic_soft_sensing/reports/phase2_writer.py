from pathlib import Path
from typing import Any


def write_phase2_report(path: Path, e1: dict[str, Any], e2: dict[str, Any]) -> None:
    lines = ["# Phase 2：Transfer 完成报告", "", "本阶段按初始方案顺序完成 E1 能力检索与 E2 同设备时间迁移。研究目标仍为完整 Agentic Soft Sensing 体系；不把本阶段结果当作跨设备或 LLM Agent 增益证明。", "", "## E1：能力画像与检索", "", "独立人工定义的任务—模型兼容性基准共 10 个任务。M4 为确定性能力规划模块，不是 LLM；M5 为完整画像规则基线。", "", "| 方法 | Precision | Recall | F1 | 不兼容拒绝率 | Top-1 | 精确集合匹配 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for row in e1["summary"]:
        lines.append(f"| {row['method']} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1']:.3f} | {row['incompatible_rejection_rate']:.3f} | {row['top1_accuracy']:.3f} | {row['exact_set_match']:.3f} |")
    lines += ["", "M4 与 M5 在当前基准上可能具有相同正确率；这不构成 Agent 优于规则的证据。后续 H5 仍需工具级、规则、无 Agent 与可选 LLM 对照。", "", "## E2：同设备时间迁移", "", "源域为较早时间块，目标域再分为适配池、验证集、测试集。目标标签预算按适配池比例计算；未标注目标特征允许用于域对齐。验证/测试标签不用于 T5/T6 选择。Oracle 仅用于事后策略选择分析。", "", "| 标签延迟 | 预算 | T0 从头 | T1 直接 | T2 微调 | T3 特征对齐 | T4 CORAL | T5 规则 | T6 能力规划 |", "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for lag in e2["config"]["release_lags_minutes"]:
        for budget in e2["config"]["target_label_budgets"]:
            values = []
            for strategy in ("T0_from_scratch", "T1_direct", "T2_fine_tune", "T3_feature_alignment", "T4_coral", "T5_rule_selection", "T6_agent_selection"):
                row = next(r for r in e2["summary"] if r["release_lag_minutes"] == lag and r["budget_fraction"] == budget and r["strategy"] == strategy)
                values.append("—" if not row["available"] else f"{row['test_rmse_mean']:.4f}±{row['test_rmse_std']:.4f}")
            lines.append(f"| {lag} min | {budget:.0%} | " + " | ".join(values) + " |")
    direct_wins = 0
    total = 0
    for lag in e2["config"]["release_lags_minutes"]:
        for budget in e2["config"]["target_label_budgets"]:
            rows = [r for r in e2["summary"] if r["release_lag_minutes"] == lag and r["budget_fraction"] == budget and r["available"]]
            direct = next(r for r in rows if r["strategy"] == "T1_direct")
            total += 1
            if direct["test_rmse_mean"] <= min(r["test_rmse_mean"] for r in rows):
                direct_wins += 1
    lines += ["", "## 关键结果与失败案例", "", f"- 在当前同设备时间切分中，直接迁移 T1 在 {direct_wins}/{total} 个标签延迟×预算场景中取得最低或并列最低测试 RMSE。", "- 0% 预算下，固定规则与能力规划均因分布差异选择 CORAL，但测试误差高于直接迁移；这是负迁移/策略选择失败案例，不能据此声称自适应总是有益。", "- T6 在部分小预算场景接近或等于 T1，但没有跨预算稳定优于直接迁移；H2 不可据单一切分宣称普遍成立。", "", "## 证据边界", "", "- 0% 目标标签时，T0/T2 不可用，已标为 N/A。",  "- T6 是确定性能力规划器，使用所选目标适配标签做内部时间外 holdout；不是 LLM，也不使用最终验证/测试标签选择策略。", "- 负迁移率、相对从头训练变化、策略选择正确率和运行耗时保存在 `e2_results.json` / `e2_summary.csv`。", "- 本实验是同设备跨时间迁移；不构成跨设备或跨工艺泛化证据。", "- H1/H2 的结果需要结合失败案例、效应大小与后续消融解释；当前不宣称普遍优越。", "", "## 下一步", "", "Phase 3 / E3：随机、连续、结构性、重要性驱动与联合缺失；M0–M7 对照、风险–覆盖率与拒绝机制。"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
