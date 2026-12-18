from pathlib import Path
from typing import Any


def _fmt(value: float | None, digits: int = 4) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _rate(value: float | None) -> str:
    return "—" if value is None else f"{value:.2%}"


def _row(result: dict[str, Any], lag: int, scenario: str, strategy: str) -> dict[str, Any]:
    return next(item for item in result["summary"] if item["release_lag_minutes"] == lag and item["scenario"] == scenario and item["strategy"] == strategy)


def write_phase5_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]
    scenarios = [(lag, scenario) for lag in cfg["release_lags_minutes"] for scenario in cfg["scenarios"]]
    s3_best = sum(min(result["strategies"], key=lambda strategy: _row(result, lag, scenario, strategy)["test_rmse_mean"]) == "S3_online" for lag, scenario in scenarios)
    s0_better = {strategy: sum(_row(result, lag, scenario, "S0_static")["test_rmse_mean"] < _row(result, lag, scenario, strategy)["test_rmse_mean"] for lag, scenario in scenarios) for strategy in ("S1_periodic", "S2_rule", "S4_shadow")}
    gated_better_shadow = sum(_row(result, lag, scenario, "S5_gated")["test_rmse_mean"] < _row(result, lag, scenario, "S4_shadow")["test_rmse_mean"] for lag, scenario in scenarios)
    def event_rate(event_type, field):
        rows = [row for row in result["drift_events"] if row["type"] == event_type and row[field] is not None]
        return sum(row[field] for row in rows) / len(rows) if rows else None
    lines = [
        "# Phase 5：Lifecycle / E5 完成报告", "",
        "本阶段按原始方案实施漂移监控、候选生成、影子评估、独立准入、版本发布、监控和回退。高炉仍为单设备历史数据；所有漂移/故障事件为已知受控干预，不是现场故障标签。", "",
        "## 实验设计", "",
        f"- 共同目标样本：{result['common_target_rows']}；标签延迟假设：{', '.join(map(str, cfg['release_lags_minutes']))} 分钟；种子：{', '.join(map(str, cfg['seeds']))}。",
        f"- 70/15/15 时间切分；chunk={cfg['chunk_rows']} 行；滚动历史={cfg['history_window_rows']} 行；候选训练/影子保留={cfg['history_window_rows'] - cfg['shadow_rows']}/{cfg['shadow_rows']} 行。",
        f"- 所有离散候选 S1/S2/S4/S5 使用相同的 {cfg['history_window_rows'] - cfg['shadow_rows']} 行训练窗口（最近 {cfg['shadow_rows']} 个已发布标签保留为影子）；S1/S2 不使用该保留窗口训练。", 
        "- S0 静态训练基线；S1 周期重训；S2 规则漂移适配；S3 在线残差 SGD；S4 影子 RMSE；S5 独立准入 + 回退。S4/S5 为确定性规划器，不是 LLM。", 
        "- 共同输出安全层对越界预测逐行回退到物理投影后的稳定基线；S0 也使用该投影。原始基线 RMSE 与越界率另行保存，Phase 1 原始基线不变。", 
        f"- 事件：{', '.join(cfg['event_types'])}；每事件 {cfg['event_length_rows']} 行；位置由种子扰动且不重叠。目标/条件/持续误差事件会按标签发布时刻因果传播到后续 `last_si`/`si_mean_3`，合成目标限制在物理范围内。", 
        "- 漂移参考为冻结原始基线的协变量 z-score、输入缺失比例和已发布标签残差 EWMA；同一漂移信号共享给 S2/S4/S5，确保触发公平。", 
        "- 所有候选更新与回退监控只使用 `target_time + label_lag <= forecast_origin` 的标签；事后错误更新/回退评估不参与当时决策。", "",
        "## 预注册准入与回退", "",
        f"- S5 影子样本至少 {cfg['min_shadow_rows']}；候选 RMSE 至少改善 {_rate(cfg['min_improvement'])}；风险增幅不超过 {_rate(cfg['max_risk_increase'])}，绝对不安全率不超过 {_rate(cfg['max_unsafe_rate'])}。",
        f"- 不安全定义：绝对误差 > {cfg['error_tolerance']}（Si 百分点）；区间覆盖至少 {_rate(cfg['min_interval_coverage'])}，区间由验证集 {_rate(cfg['interval_confidence'])} 残差分位数校准。",
        f"- 输入过程特征缺失比例上限 {_rate(cfg['max_input_missing_fraction'])}；已知标签历史/输出物理范围 [{cfg['physical_min']}, {cfg['physical_max']}]；证据不足保持当前模型。",
        f"- 回退：最近 {cfg['monitor_window_chunks']} 个 chunk 的已发布标签上，当前 RMSE 比冻结稳定基线 v0_base 退化超过 {_rate(cfg['rollback_degradation'])}，或输出门控回退比例超过 {_rate(cfg['rollback_output_fallback_fraction'])}，连续 {cfg['rollback_persistence_chunks']} 个监控窗口；回退后冷却 {cfg['rollback_cooldown_chunks']} 个 chunk。", 
        "- S4 仅要求影子 RMSE 严格改善且预测有限；S5 额外检查风险、覆盖、输入质量、物理范围和人工审批接口（本实验关闭人工审批）。", "",
        "## 漂移检测（种子平均）", "",
        "| 标签延迟 | 场景 | Precision | Recall | F1 | 误报率 | 漏报率 | 事件检测率 | 延迟（行） | 专用信号检测率 | 专用延迟 |", "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|", 
    ]
    for row in result["drift_summary"]:
        lines.append(f"| {row['release_lag_minutes']} | {row['scenario']} | {_fmt(row['precision_mean'])} | {_fmt(row['recall_mean'])} | {_fmt(row['f1_mean'])} | {_rate(row['false_positive_rate_mean'])} | {_rate(row['false_negative_rate_mean'])} | {_rate(row['event_detection_rate_mean'])} | {_fmt(row['mean_detection_delay_rows_mean'])} | {_rate(row['specific_event_detection_rate_mean'])} | {_fmt(row['mean_specific_detection_delay_rows_mean'])} |")
    lines += ["", "### 逐事件检测（stress；事件前已有告警不计为新检测）", "", "| 标签延迟 | 事件 | 总体检测率 | 总体延迟（行） | 专用信号检测率 | 专用延迟 |", "|---:|---|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for event_type in cfg["event_types"]:
            rows = [row for row in result["drift_events"] if row["release_lag_minutes"] == lag and row["type"] == event_type]
            delays = [row["delay_rows"] for row in rows if row["delay_rows"] is not None]
            rate = sum(row["detected"] for row in rows) / len(rows) if rows else None
            delay = sum(delays) / len(delays) if delays else None
            specific = [row["specific_detected"] for row in rows if row["specific_detected"] is not None]
            specific_delays = [row["specific_delay_rows"] for row in rows if row["specific_delay_rows"] is not None]
            specific_rate = sum(specific) / len(specific) if specific else None
            specific_delay = sum(specific_delays) / len(specific_delays) if specific_delays else None
            lines.append(f"| {lag} | {event_type} | {_rate(rate)} | {_fmt(delay)} | {_rate(specific_rate)} | {_fmt(specific_delay)} |")
    lines += ["", "## S0–S5 性能与风险（测试集，种子平均）", "", "| 标签延迟 | 场景 | 方法 | RMSE | MAE | 不安全率 | 覆盖率 | 部署次数 | 错误更新（固定） | 错误更新（活跃期） | 回退次数 | 回退成功率 | 版本切换 |", "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for scenario in cfg["scenarios"]:
            for strategy in result["strategies"]:
                row = _row(result, lag, scenario, strategy)
                lines.append(f"| {lag} | {scenario} | {strategy} | {_fmt(row['test_rmse_mean'])} | {_fmt(row['test_mae_mean'])} | {_rate(row['unsafe_rate_mean'])} | {_rate(row['interval_coverage_mean'])} | {_fmt(row['updates_mean'], 2)} | {_rate(row['wrong_update_rate_pooled'])} | {_rate(row['active_wrong_update_rate_pooled'])} | {_fmt(row['rollback_count_mean'], 2)} | {_rate(row['rollback_success_rate_pooled'])} | {_fmt(row['version_switches_mean'], 2)} |")
    lines += ["", "## 适配成本与部署后风险", "", "| 标签延迟 | 场景 | 方法 | 提案 | 影子 | S5 门控拒绝 | 在线更新（测试） | 输出回退行 | 推理 ms/行 | 适配 s/提案 | 部署后 RMSE（实时） | 部署后不安全率（实时） | 人工干预 |", "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for lag in cfg["release_lags_minutes"]:
        for scenario in cfg["scenarios"]:
            for strategy in result["strategies"]:
                row = _row(result, lag, scenario, strategy)
                lines.append(f"| {lag} | {scenario} | {strategy} | {_fmt(row['proposals_mean'], 2)} | {_fmt(row['shadow_evaluations_mean'], 2)} | {_fmt(row['gate_rejections_mean'], 2)} | {_fmt(row['online_test_updates_mean'], 2)} | {_fmt(row['output_gate_fallbacks_mean'], 2)} | {_fmt(row['mean_inference_ms_per_row_mean'], 3)} | {_fmt(row['mean_adaptation_seconds_per_proposal_mean'], 3)} | {_fmt(row['post_deploy_live_rmse_mean'])} | {_rate(row['post_deploy_live_unsafe_rate_mean'])} | {_fmt(row['human_interventions_mean'], 2)} |")
    lines += ["", "## 门控与沙箱压力测试", "", "| 测试 | 结果 | 原因/错误 |", "|---|---|---|"]
    for item in result["gate_stress"]:
        lines.append(f"| gate:{item['case']} | {'接受' if item['accepted'] else '拒绝'} | {', '.join(item['reasons']) or '—'} |")
    for item in result["sandbox_stress"]:
        lines.append(f"| sandbox:{item['case']} | {'成功' if item['success'] else '隔离失败'} | {item['error'] or '—'} |")
    lines += ["", "## H7/H8 证据与失败案例", ""]
    for lag in cfg["release_lags_minutes"]:
        for scenario in cfg["scenarios"]:
            rows = {strategy: _row(result, lag, scenario, strategy) for strategy in result["strategies"]}
            static = rows["S0_static"]; gated = rows["S5_gated"]; shadow = rows["S4_shadow"]
            best = min(rows, key=lambda key: rows[key]["test_rmse_mean"])
            lines.append(f"- 标签延迟 {lag} / {scenario}：最低测试 RMSE 为 {best}（{_fmt(rows[best]['test_rmse_mean'])}）；S0 {_fmt(static['test_rmse_mean'])}、S4 {_fmt(shadow['test_rmse_mean'])}、S5 {_fmt(gated['test_rmse_mean'])}。原始 S0 RMSE {_fmt(static['base_raw_rmse_mean'])}，原始越界率 {_rate(static['base_raw_physical_violation_rate_mean'])}。")
            if gated["updates_mean"] == 0:
                lines.append(f"- 标签延迟 {lag} / {scenario}：S5 未部署候选，不能用该场景声称门控后性能增益；可报告准入拒绝与保持稳定版本。")
            else:
                lines.append(f"- 标签延迟 {lag} / {scenario}：S5 部署 {_fmt(gated['updates_mean'], 2)} 次，固定/活跃期错误更新率 {_rate(gated['wrong_update_rate_pooled'])}/{_rate(gated['active_wrong_update_rate_pooled'])}，活跃期实时输出错误率 {_rate(gated['active_wrong_live_update_rate_pooled'])}；S4 固定/活跃期 {_rate(shadow['wrong_update_rate_pooled'])}/{_rate(shadow['active_wrong_update_rate_pooled'])}。")
            if gated['test_rmse_mean'] < shadow['test_rmse_mean'] and gated['test_rmse_mean'] > static['test_rmse_mean']:
                lines.append(f"- 标签延迟 {lag} / {scenario}：S5 相对 S4 的 RMSE 更低，但仍未优于 S0；这是门控/回退缓解适配失败的证据，不是普遍增益。")
            if gated['test_rmse_mean'] < static['test_rmse_mean']:
                lines.append(f"- 标签延迟 {lag} / {scenario}：S5 略优于 S0（差值 {_fmt(static['test_rmse_mean'] - gated['test_rmse_mean'])}）；单切分且未做统计检验，不能据此声称 H7 普遍成立。")
            if gated['active_wrong_update_rate_pooled'] is not None and gated['wrong_update_rate_pooled'] is not None and gated['active_wrong_update_rate_pooled'] - gated['wrong_update_rate_pooled'] >= .2:
                lines.append(f"- 标签延迟 {lag} / {scenario}：S5 固定窗口错误更新率 {_rate(gated['wrong_update_rate_pooled'])}，活跃期 {_rate(gated['active_wrong_update_rate_pooled'])}；短窗口未暴露后期失败，回退仍有价值。")
    lines += [
        f"- H7（受约束部署优于无门控）仅可由同一数据、同一触发与同一候选训练窗口下的 S4/S5 对照支持；当前 S5 在 {gated_better_shadow}/{len(scenarios)} 个场景的 RMSE 低于 S4，但单切分且未做统计检验，不能声称普遍增益。", 
        f"- H8（证据不足保持模型可能更优）仅可由 S0 与适配策略的比较及拒绝/错误更新证据支持；S0 优于 S1/S2/S4 的场景数分别为 {s0_better['S1_periodic']}/{s0_better['S2_rule']}/{s0_better['S4_shadow']}（共 {len(scenarios)}），而 S3 在线基线在 {s3_best}/{len(scenarios)} 个场景最低，故不能声称保持模型普遍更优。S3 使用逐标签更新与验证 warm-start，不是 Agent 增益证据。", 
        "- 错误更新率：固定窗口为部署后 2 个 chunk；活跃期为直到下一次部署/回退。均比较候选原始预测与部署前实时模型；另存 live 输出错误率。回退成功率比较稳定基线实时输出与失败候选原始预测。两者均为事后反事实评价，不参与实时决策。", 
        f"- S3 在线更新次数是逐标签更新次数，不是离散版本发布次数；其验证集 warm-start 与测试集更新分开记录。标准化特征裁剪到 ±{cfg['online_feature_clip']}，更新残差裁剪到 ±{cfg['online_update_residual_clip']}，防止极端传感器值导致 SGD 发散；裁剪计数另存。", 
        "- 资源隔离仅为进程 + 超时 + 地址空间上限，不是对恶意代码的安全沙箱；fork RSS 包含继承基线，不能解释为候选增量内存。",
        "- 人工干预次数为 0，表示离线实验未调用人工审批，不代表真实部署人工负担为零。", 
        f"- 专用信号检测用于解释总体告警已在事件前存在的情况：输入质量下降总体/专用检测率 {_rate(event_rate('input_quality', 'detected'))}/{_rate(event_rate('input_quality', 'specific_detected'))}；目标分布变化总体/残差专用检测率 {_rate(event_rate('target_shift', 'detected'))}/{_rate(event_rate('target_shift', 'specific_detected'))}。专用信号不替代总体误报/漏报，也不能据此声称目标漂移诊断正确。", 
        "- 首轮诊断发现自然极端 `Tp8` 标准化值约 38 可使未裁剪 SGD 发散；本版增加固定特征/残差裁剪并完整重跑，不将首轮数值与修复后结果混用。", 
        f"- 回退失败共 {sum(row['success'] is False for row in result['rollbacks'])} 次；失败案例保存在 `e5_rollbacks.csv`，不能声称回退必然成功。", "", 
        "## 产物", "",
        "- `e5_results.json`：完整 E5 结果、配置、门控/沙箱压力测试与版本历史。",
        "- `e5_summary.csv` / `e5_detail.csv` / `e5_timeline.csv`：策略汇总、逐 seed 与 chunk 结果。",
        "- `e5_drift.csv` / `e5_drift_events.csv`：漂移指标与事件检测延迟。",
        "- `e5_decisions.csv` / `e5_post_deploy.csv` / `e5_rollbacks.csv` / `e5_version_history.csv` / `e5_model_cards.csv`：准入、错误更新、回退与模型版本。", 
        "- `e5_predictions.csv.gz`：逐行预测、版本、漂移证据与事件真值。",
        "- `run_manifest.json` / `trace.jsonl` / `run.log`：复现与审计。", "",
        "## 下一步", "", "E6：A1–A9 消融、滚动时间块、工况/模型家族泛化与成本/时延；外部数据仅在语义与时间协议满足时开展。",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
