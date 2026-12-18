from pathlib import Path
from typing import Any


def _fmt(value, digits=4):
    return "—" if value is None else f"{value:.{digits}f}"


def _rate(value):
    return "—" if value is None else f"{value:.2%}"


def _find(rows, **filters):
    return next((row for row in rows if all(row.get(key) == value for key, value in filters.items())), None)


def write_phase6_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]["phase6"]
    lines = [
        "# E6：消融、泛化与效率完成报告", "",
        "本阶段按原稿 §6.7 实施 A1–A9、滚动时间块、工况代理、缺失机制、目标标签预算、模型家族与成本评估。高炉仍为单设备历史数据；所有缺失与生命周期事件是受控模拟。", "",
        "## 设计与边界", "",
        f"- 共同目标样本：{result['common_target_rows']}；标签发布延迟假设：{', '.join(map(str, cfg['release_lags_minutes']))} 分钟；种子：{', '.join(map(str, cfg['seeds']))}。真实发布时间/时区未知。",
        f"- 完整实验耗时 {result['elapsed_seconds']:.2f} 秒；生命周期 {len(result['lifecycle'])} 次运行，配对统计 {len(result['statistics'])} 项。",
        f"- 扩展窗口：训练结束比例 {', '.join(map(str, cfg['rolling_train_end_fractions']))}；验证/测试各占全体 {cfg['rolling_validation_fraction']:.1%}/{cfg['rolling_test_fraction']:.1%}；三个测试时间块互不重叠。",
        f"- 目标标签预算：{', '.join(f'{value:.0%}' for value in cfg['target_label_budgets'])}；缺失机制：{', '.join(cfg['missing_mechanisms'])}；比例：{', '.join(f'{value:.0%}' for value in cfg['missing_ratios'])}。",
        f"- 模型家族：{', '.join(cfg['model_families'])}；工况代理为训练集分位数（{', '.join(cfg['regime_features'])}），不是专家标注工况。",
        f"- 统计：{cfg['block_days']} 天时间块、按 fold 分层配对 Bootstrap（{cfg['bootstrap_resamples']} 次）、Holm 多重比较校正；正差值表示对照 RMSE 高于 A0（A0 更优）。",
        f"- A8：可执行的是确定性规划器→固定规则代理；字面 LLM→规则状态为 `{result['llm']['status']['status']}`。A9 只生成计划、不执行专业工具，数值下游标记为不可用。", "",
        "## A1–A9 模块映射", "", "| 消融 | 被移除模块 | 真实执行位置 | 说明 |", "|---|---|---|---|",
    ]
    for item in result["variants"]:
        lines.append(f"| {item['variant']} | {item['module']} | {item['benchmark']} | {item['description']} |")
    lines += ["", "## A1：能力画像与检索", "", "| 方法 | F1 | 精确集合 | Top-1 | 不兼容拒绝 | 规划耗时 s |", "|---|---:|---:|---:|---:|---:|"]
    for row in result["retrieval_summary"]:
        lines.append(f"| {row['variant']} | {_fmt(row['f1'])} | {_rate(row['exact_set_match'])} | {_rate(row['top1_accuracy'])} | {_rate(row['incompatible_rejection_rate'])} | {_fmt(row['planning_seconds'], 6)} |")
    lines += ["", "## A3/A8：迁移与目标标签预算", "", "| 延迟 | 预算 | A0 RMSE | A1 无画像 | A3 固定直传 | A8 固定规则 | A0 选择策略 |", "|---:|---:|---:|---:|---:|---:|---|"]
    for lag in cfg["release_lags_minutes"]:
        for budget in cfg["target_label_budgets"]:
            rows = {variant: _find(result["transfer_summary"], release_lag_minutes=lag, budget_fraction=budget, variant=variant) for variant in ("A0_full", "A1_no_capability", "A3_no_transfer_agent", "A8_rules")}
            selected = sorted({row["selected_strategy"] for row in result["transfer"] if row["release_lag_minutes"] == lag and row["budget_fraction"] == budget and row["variant"] == "A0_full" and row["selected_strategy"]})
            lines.append(f"| {lag} | {_rate(budget)} | {_fmt(rows['A0_full']['rmse_mean'])} | {_fmt(rows['A1_no_capability']['rmse_mean'])} | {_fmt(rows['A3_no_transfer_agent']['rmse_mean'])} | {_fmt(rows['A8_rules']['rmse_mean'])} | {', '.join(selected)} |")
    transfer_conditions = [(lag, budget) for lag in cfg["release_lags_minutes"] for budget in cfg["target_label_budgets"]]
    direct_wins = sum(_find(result["transfer_summary"], release_lag_minutes=lag, budget_fraction=budget, variant="A3_no_transfer_agent")["rmse_mean"] < _find(result["transfer_summary"], release_lag_minutes=lag, budget_fraction=budget, variant="A0_full")["rmse_mean"] for lag, budget in transfer_conditions)
    direct_ties = sum(abs(_find(result["transfer_summary"], release_lag_minutes=lag, budget_fraction=budget, variant="A3_no_transfer_agent")["rmse_mean"] - _find(result["transfer_summary"], release_lag_minutes=lag, budget_fraction=budget, variant="A0_full")["rmse_mean"]) < 1e-12 for lag, budget in transfer_conditions)
    lines.append(f"- A3 固定直传在 {direct_wins}/{len(transfer_conditions)} 个延迟×预算条件点估计低于 A0，另有 {direct_ties} 个并列；不能据此声称迁移 Agent 普遍增益。")
    lines += ["", "## A2/A4/A8：缺失适应（种子与 fold 平均）", "", "| 延迟 | 机制 | 比例 | A0 | A2 无特征知识 | A4 固定 Median | A8 固定规则 | 固定 KNN |", "|---:|---|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for mechanism in cfg["missing_mechanisms"]:
            for ratio in cfg["missing_ratios"]:
                rows = {variant: _find(result["missingness_summary"], release_lag_minutes=lag, mechanism=mechanism, ratio=ratio, variant=variant) for variant in ("A0_full", "A2_no_feature_knowledge", "A4_no_adaptation_agent", "A8_rules", "M2_knn")}
                lines.append(f"| {lag} | {mechanism} | {_rate(ratio)} | {_fmt(rows['A0_full']['rmse_mean'])} | {_fmt(rows['A2_no_feature_knowledge']['rmse_mean'])} | {_fmt(rows['A4_no_adaptation_agent']['rmse_mean'])} | {_fmt(rows['A8_rules']['rmse_mean'])} | {_fmt(rows['M2_knn']['rmse_mean'])} |")
    missing_conditions = [(lag, mechanism, ratio) for lag in cfg["release_lags_minutes"] for mechanism in cfg["missing_mechanisms"] for ratio in cfg["missing_ratios"]]
    adaptation_wins = sum(_find(result["missingness_summary"], release_lag_minutes=lag, mechanism=mechanism, ratio=ratio, variant="A0_full")["rmse_mean"] < _find(result["missingness_summary"], release_lag_minutes=lag, mechanism=mechanism, ratio=ratio, variant="A4_no_adaptation_agent")["rmse_mean"] for lag, mechanism, ratio in missing_conditions)
    lines.append(f"- A0 在 {adaptation_wins}/{len(missing_conditions)} 个延迟×机制×比例条件点估计低于固定 Median（A4）；统计显著性须看逐条件 Holm 结果，不能把点估计当作普遍结论。")
    lines += ["", "## A5/A6/A7/A8：生命周期与 H7/H8", "", "| 延迟 | 场景 | 方法 | RMSE | 不安全率 | 覆盖 | 更新 | 错误更新（固定） | 回退 | 回退被抑制 | 推理 ms/行 | 适配 s/提案 |", "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for scenario in cfg["lifecycle_scenarios"]:
            for variant in cfg["lifecycle_variants"]:
                row = _find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant=variant)
                lines.append(f"| {lag} | {scenario} | {variant} | {_fmt(row['rmse_mean'])} | {_rate(row['unsafe_rate_mean'])} | {_rate(row['interval_coverage_mean'])} | {_fmt(row['updates_mean'], 2)} | {_rate(row['wrong_update_rate_mean'])} | {_fmt(row['rollback_count_mean'], 2)} | {_fmt(row['rollback_suppressed_mean'], 2)} | {_fmt(row['mean_inference_ms_per_row_mean'], 3)} | {_fmt(row['mean_adaptation_seconds_per_proposal_mean'], 3)} |")
    for lag in cfg["release_lags_minutes"]:
        for scenario in cfg["lifecycle_scenarios"]:
            full = _find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant="A0_full")
            refs = {variant: _find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant=variant) for variant in ("S0_static", "S3_online", "S4_shadow", "A5_no_gate", "A7_no_rollback")}
            lines.append(f"- {lag} 分钟 / {scenario}：A0 RMSE {_fmt(full['rmse_mean'])}；相对 S0/S3/S4/A5/A7 的差值（对照−A0）分别为 {', '.join(_fmt(refs[key]['rmse_mean'] - full['rmse_mean']) for key in refs)}。正值表示 A0 更优，不能仅凭点估计声称普遍成立。")
    conditions = [(lag, scenario) for lag in cfg["release_lags_minutes"] for scenario in cfg["lifecycle_scenarios"]]
    def wins(variant, better_than_full=False):
        return sum((_find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant=variant)["rmse_mean"] < _find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant="A0_full")["rmse_mean"]) if better_than_full else (_find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant="A0_full")["rmse_mean"] < _find(result["lifecycle_summary"], release_lag_minutes=lag, scenario=scenario, variant=variant)["rmse_mean"]) for lag, scenario in conditions)
    def significant(variant):
        return sum(row["component"] == "lifecycle" and row["variant"] == variant and row["p_holm"] is not None and row["p_holm"] < cfg["significance"] for row in result["statistics"])
    lines.append(f"- H7：A0 在 {wins('S4_shadow')}/{len(conditions)} 个条件点估计低于 S4（Holm 显著 {significant('S4_shadow')}/{len(conditions)}）；低于无门控 A5 {wins('A5_no_gate')}/{len(conditions)}、低于无回退 A7 {wins('A7_no_rollback')}/{len(conditions)}。这支持门控/回退的局部价值，不是普遍 Agent 增益。")
    lines.append(f"- H8：S0 点估计在 {wins('S0_static', True)}/{len(conditions)} 个条件低于 A0（Holm 显著 {significant('S0_static')}/{len(conditions)}）；S3 在线基线在 {wins('S3_online', True)}/{len(conditions)} 个条件低于 A0（Holm 显著 {significant('S3_online')}/{len(conditions)}）。因此不能声称保持模型普遍最优，也不能把 S3 增益归因于 Agent。")
    lines += ["", "## 模型家族与工况代理", "", "| 延迟 | 模型 | 全体 RMSE | 训练 s | 推理 ms/行 |", "|---:|---|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for model in cfg["model_families"]:
            row = _find(result["model_summary"], release_lag_minutes=lag, model=model, axis="all", regime="all")
            lines.append(f"| {lag} | {model} | {_fmt(row['rmse_mean'])} | {_fmt(row['fit_seconds_mean'], 3)} | {_fmt(row['mean_inference_ms_per_row_mean'], 3)} |")
    lines += ["", "| 延迟 | 工况代理 | 低 | 中 | 高 |", "|---:|---|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for axis in cfg["regime_features"]:
            rows = {regime: _find(result["model_summary"], release_lag_minutes=lag, model="ridge", axis=axis, regime=regime) for regime in ("low", "mid", "high")}
            lines.append(f"| {lag} | {axis} | {_fmt(rows['low']['rmse_mean'] if rows['low'] else None)} | {_fmt(rows['mid']['rmse_mean'] if rows['mid'] else None)} | {_fmt(rows['high']['rmse_mean'] if rows['high'] else None)} |")
    absent = [(lag, axis, regime) for lag in cfg["release_lags_minutes"] for axis in cfg["regime_features"] for regime in ("low", "mid", "high") if _find(result["model_summary"], release_lag_minutes=lag, model="ridge", axis=axis, regime=regime) is None]
    if absent:
        lines.append(f"- 以下工况代理在所有测试折中均无样本，显示为 —：{', '.join(f'{lag}/{axis}/{regime}' for lag, axis, regime in absent)}；这是分布覆盖不足，不是零误差。")
    lines += ["", "## A9：仅规划、不使用专业算法工具", "", "| 方法 | 计划正确率 | 依赖完整率 | 计划工具数 | 执行工具数 | 下游可用 |", "|---|---:|---:|---:|---:|---:|"]
    for row in result["operator_summary"]:
        lines.append(f"| {row['variant']} | {_rate(row['plan_correct_mean'])} | {_rate(row['dependency_complete_mean'])} | {_fmt(row['planned_tool_calls_mean'], 2)} | {_fmt(row['executed_tool_calls_mean'], 2)} | {_rate(row['downstream_available_mean'])} |")
    literal = result.get("llm", {}).get("literal_comparison", [])
    if literal:
        summary = result["llm"]["summary"]
        lines += ["", f"字面 LLM 算子对照：{summary['completed']}/{summary['tasks']} 完成，计划正确 {summary['plan_correct']}/{summary['tasks']}，执行成功率 {_rate(summary['execution_success_rate'])}；仅为合成算子任务。", ""]
    lines += ["", "## 配对时间块统计（关键对照）", "", "| 组件 | 延迟 | 条件 | 对照 | ΔRMSE | 95% CI | Holm p | 块数 |", "|---|---:|---|---|---:|---|---:|---:|"]
    for row in result["statistics"]:
        if row["component"] == "lifecycle" or (row["component"] == "transfer" and row.get("budget_fraction") in (0.0, .20)) or (row["component"] == "missingness" and row.get("mechanism") == "mcar" and row.get("ratio") == .30) or row["component"] == "model_family":
            condition = row.get("scenario") or row.get("mechanism") or (f"budget={row['budget_fraction']:.0%}" if row.get("budget_fraction") is not None else "all")
            if row.get("ratio") is not None: condition = f"{condition}/{row['ratio']}"
            lines.append(f"| {row['component']} | {row['release_lag_minutes']} | {condition} | {row['variant']} | {_fmt(row['delta_rmse'])} | [{_fmt(row['ci_low'])}, {_fmt(row['ci_high'])}] | {_fmt(row['p_holm'])} | {row['n_blocks']} |")
    lines += ["", "## 效率与资源", "", "| 组件 | 平均墙钟 s | 平均 CPU s | CPU/墙钟 | 峰值 RSS MB |", "|---|---:|---:|---:|---:|"]
    for component in ("transfer", "missingness", "model_family", "lifecycle"):
        subset = [row for row in result["resources"] if row["component"] == component]
        wall = sum(row["wall_seconds"] for row in subset) / len(subset)
        cpu = sum(row["cpu_seconds"] for row in subset) / len(subset)
        peak = max(row["peak_rss_mb"] for row in subset if row["peak_rss_mb"] is not None) if any(row["peak_rss_mb"] is not None for row in subset) else None
        lines.append(f"| {component} | {_fmt(wall, 3)} | {_fmt(cpu, 3)} | {_fmt(cpu / wall, 3)} | {_fmt(peak, 1)} |")
    lines += ["", "- 峰值 RSS 是进程累计峰值，不是组件增量内存；生命周期沙箱 fork RSS 包含继承内存。时延是当前环境的观测值，不是生产 SLA。", "- 工具调用次数、规划时延、算子执行时延、迁移拟合、插补、推理、适配与 CPU 资源均保存到 CSV。迁移 T0/T2 分别计时，共享域上下文另列；缺失的规划、测试动作预测与 KNN 插补分开计时，验证/测试共同插补成本另列。", "", "## 外部数据与未完成边界", "", f"- ZJU 状态：`{result['external_readiness']['status']}`；阻塞项：{', '.join(result['external_readiness'].get('blockers', [])) or '—'}。本阶段不做跨设备训练或迁移。", f"- 字面 A8 LLM→规则：`{result['llm']['status']['status']}`；现有 A8 规则对照不是 LLM 收益证据。", "- A9 计划正确不等于数值任务成功；未执行工具时下游不可用。", "- 单设备、三折测试、受控事件和代理工况不能替代跨设备/跨工艺或真实故障验证。", "", "## 产物", "", "- `e6_results.json`：完整配置、消融、泛化、统计、效率、外部准备度与 LLM 状态。", "- `e6_retrieval.csv` / `e6_transfer_detail.csv` / `e6_missing_detail.csv` / `e6_model_detail.csv` / `e6_lifecycle_detail.csv`：逐任务/种子/折结果。", "- `e6_statistics.csv`：配对块 Bootstrap、置信区间、原始 p 与 Holm p。", "- `e6_lifecycle_decisions.csv` / `e6_lifecycle_predictions.csv.gz`：版本、准入、回退与逐行预测。", "- `e6_operator.csv` / `e6_efficiency.csv` / `e6_resources.csv`：A9 工具执行、规划/算子时延与 CPU/内存。", "- `run_manifest.json` / `trace.jsonl` / `run.log`：复现与审计。", "", "## 下一步", "", "P3 仅在外部设备语义、单位、时间可用性和标签协议满足后开展；字面 A8 需要显式注入 LLM 客户端并记录调用/成本。", ""]
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text("\n".join(lines), encoding="utf-8")
