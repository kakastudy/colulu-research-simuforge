from pathlib import Path
from typing import Any


def write_phase1_report(path: Path, audit: dict[str, Any], baseline: dict[str, Any], registry: dict[str, Any]) -> None:
    m = audit["mendeley"]
    z = audit["zju"]
    lines = [
        "# Phase 1：Foundation 完成报告",
        "",
        "本报告只覆盖初始方案的 P0 与 Phase 1。研究目标仍是完整 Agentic Soft Sensing 体系；迁移、缺失适配、智能诊断和生命周期尚未声称完成。",
        "",
        "## 1. 数据审计",
        "",
        f"- Mendeley 主数据：{m['process']['rows']:,} 条小时过程记录，{m['labels']['rows']:,} 条 Si 标签。",
        f"- Mendeley 第二工作簿：{m['subset_process']['rows']} 条过程记录、{m['subset_labels']['rows']} 条 Si 标签；精确重合检查：{m['subset_overlap']['subset_is_exact_overlap']}。",
        f"- Mendeley 实际工况标签：{', '.join(m['states'].keys())}。",
        f"- ZJU 外部数据：{z['workbook']['rows']:,} 条带时间戳记录；`Fomer SI` 与上一行 `SI` 精确相等次数：{z['former_si']['exact_previous_target_count']}。",
        "- 两套数据均未发现有效列空值；这不代表真实故障或缺失机制已验证。",
        "- 标签实际发布时间/时区未提供。默认实验设置为 60 分钟前预测，分别报告标签延迟 0 与 120 分钟的假设场景；120 分钟不是现场实测。",
        f"- 两种延迟场景使用相同的 {baseline['common_target_rows']:,} 个目标时间；为公平比较，先对齐可用目标集合，再做 70/15/15 切分。", 
        "",
        "## 2. 基线结果",
        "",
        "固定超参数；不使用测试集调参。所有模型共享时间切分、因果特征和标签可用性规则。",
        "",
        "| 标签延迟假设 | 模型 | 验证 RMSE | 测试 RMSE | 测试 MAE | 测试 R² | 测试 RMSE 95% block CI |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]
    for row in baseline["results"]:
        ci = row["test_rmse_block_bootstrap"]
        ci_text = "—" if ci["ci_low"] is None else f"{ci['ci_low']:.4f}–{ci['ci_high']:.4f}"
        r2 = row["test"]["r2"]
        lines.append(f"| {row['release_lag_minutes']} min | {row['model_id']} | {row['validation']['rmse']:.4f} | {row['test']['rmse']:.4f} | {row['test']['mae']:.4f} | {'—' if r2 is None else f'{r2:.4f}'} | {ci_text} |")
    lines += [
        "",
        "## 3. Phase 1 验收",
        "",
        f"- [x] 机器可读的模型/算子注册表：{len(registry['models'])} 个模型、{len(registry['operators'])} 个算子。",
        "- [x] 统一输入输出契约、目标单位和时间域检查。",
        "- [x] 不兼容输入可被拒绝（见单元测试）。",
        "- [x] 因果特征构建、时间切分、训练专用插补/标准化、固定种子与完整配置记录。",
        "- [x] 所有已训练模型均保存训练域、适用域、评估证据、版本和模型工件哈希。",
        "- [x] 影子/在线部署未执行；所有模型标记为不允许在线部署。",
        "",
        "## 4. 证据边界",
        "",
        "- 当前结果只证明 Phase 1 的基础设施和固定基线可运行，不证明 Agent、迁移、缺失适配或生命周期收益。",
        "- Mendeley 是单设备公开案例；ZJU 为另一个来源，但未对齐变量、单位或标签口径，尚未用于跨设备训练或验证。",
        "- 0 分钟标签延迟是时间戳即刻可用的乐观假设；120 分钟是显式敏感性假设，不是现场事实。",
        "- `Fomer SI`/`last` 的生成方式未知；ZJU 目前仅做审计，不进入 Phase 1 基线。",
        "",
        "## 5. 下一步（严格按原计划）",
        "",
        "1. Phase 2 / E1：建立独立兼容性任务基准与 M1–M5 检索对照。",
        "2. Phase 2 / E2：同设备时间域迁移、目标标签预算、T0–T6 对照、负迁移与拒绝策略。",
        "3. Phase 3 / E3：随机、连续、结构性、重要性驱动及联合缺失；M0–M7 对照和拒绝风险。",
        "4. Phase 4 / E4、Phase 5 / E5、E6 消融与外部验证依次推进。",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
