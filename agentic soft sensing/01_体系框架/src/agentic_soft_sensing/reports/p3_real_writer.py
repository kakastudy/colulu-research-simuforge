from pathlib import Path
from typing import Any


def _fmt(value: Any) -> str:
    return "—" if value is None else (f"{value:.6f}" if isinstance(value, float) else str(value))


def write_p3_real_report(path: Path, result: dict[str, Any]) -> None:
    lines = ["# P3 真实数据系统接入报告（Mendeley 单设备）", "", f"- 证据类型：`{result['evidence_kind']}`；资产：`{result['asset_id']}`；工艺：`{result['process']}`。", f"- 共同目标行：{result['common_target_rows']}；运行：{len(result['rows'])}；跨设备运行：`{result['cross_device_run']}`；跨工艺运行：`{result['cross_process_run']}`。", "- 标签延迟 0/120 分钟是显式假设，不是现场观测。受控缺失/漂移/回退是对真实时间序列的人工干预，不是观察到的工业故障。", "", "## 统一入口与真实算法", "", "`SystemWorkflow` 的六职责保持不变；`RealTools` 实现同一 `ToolProvider`，不复制一套并行算法。", ""]
    for phase, methods in result["algorithms"].items():
        lines.append(f"- **{phase}**：`{'`, `'.join(methods)}`。")
    lines.extend(["", "## 时间协议", "", "| 标签延迟 | train | validation | shadow | test |", "|---|---:|---:|---:|---:|"])
    for lag, splits in result["splits"].items():
        lines.append(f"| {lag} | {splits['train']['rows']} | {splits['validation']['rows']} | {splits['shadow']['rows']} | {splits['test']['rows']} |")
    lines.extend(["", "- 训练：仅 train 拟合稳定模型、E3 训练参考、E4 统计与集成。", "- 验证：仅 clean validation 做 E3 策略/风险与 E4 不确定性校准；E2/E5 候选仅用发布时间不晚于首个 shadow forecast origin 的 validation 标签。", "- 影子：仅使用发布时间不晚于首个 test forecast origin 的 shadow 标签；E3 风险拒绝行不进入候选准入指标。", "- 测试：只用于因果 chunk 监控（每个 chunk origin 已发布的历史标签）与最终离线评估；不参与拟合、策略选择或门控阈值。", "", "## 场景汇总", "", "| 延迟 | 场景 | 运行 | 动作 | 门控拒绝 | 回退 | 稳定 RMSE | 最终 RMSE | 预测可用率 | 区间覆盖 | 不安全率 |", "|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"])
    for row in result["summary"]:
        lines.append(f"| {row['release_lag_minutes']} | `{row['scenario']}` | {row['n_runs']} | {row['action_counts']} | {row['gate_rejections']} | {row['rollbacks']} | {_fmt(row['mean_stable_rmse'])} | {_fmt(row['mean_final_rmse'])} | {_fmt(row['mean_prediction_availability'])} | {_fmt(row['mean_test_interval_coverage'])} | {_fmt(row['mean_test_unsafe_rate'])} |")
    lines.extend(["", "## 关键职责证据", "", "| 延迟 | 场景 | seed | E4 漂移 | E3 动作 | E2 选择 | 候选 | 门控 | 动作 | 版本 |", "|---:|---|---:|---|---|---|---|---|---|---|"])
    for row in result["rows"]:
        diagnosis = next((role["evidence"] for role in row["roles"] if role["role"] == "diagnosis"), {})
        adaptation = next((role for role in row["roles"] if role["role"] == "adaptation"), {})
        transfer = next((role["evidence"] for role in row["roles"] if role["role"] == "transfer"), {})
        lines.append(f"| {row['release_lag_minutes']} | `{row['scenario']}` | {row['seed']} | {diagnosis.get('drift', False)} | {adaptation.get('action', '—')} | {transfer.get('e2_selected_strategy', '—')} | {transfer.get('selected_candidate', '—')} | {','.join(row['gate_reasons']) or '—'} | {row['action']} | {row['version']} |")
    lines.extend(["", "## 关键发现与失败边界", ""])
    clean = [row for row in result["rows"] if row["scenario"] == "clean"]
    if clean:
        counts = [next(role["evidence"] for role in row["roles"] if role["role"] == "diagnosis").get("validation_d3_counts", {}) for row in clean]
        cov = [item.get("covariate_shift", 0) for item in counts]
        lines.append(f"- 无注入 clean 上 D3 仍报告 covariate_shift：{cov} 行（各延迟 validation 共 2487 行）。没有真实故障标签，不能把这些告警解释为已验证误报率或真实故障。")
    fallback = [row for row in result["rows"] if any(role["role"] == "transfer" and role["evidence"].get("e5_final_fit") for role in row["roles"])]
    lines.append(f"- E2 选择 T1 直传时，统一入口另提 E5 生命周期 refit 供独立影子门控评估；本次实际拟合 {len(fallback)} 次。它不是 E5 优于 E2 的声明。")
    recoverable = [row for row in result["rows"] if row["scenario"] == "controlled_recoverable_shift"]
    if recoverable:
        for row in recoverable:
            if row["seed"] != 42: continue
            lines.append(f"- 受控可恢复偏移（延迟 {row['release_lag_minutes']}）：影子稳定/候选 RMSE {_fmt(row['shadow'].get('current_rmse'))}/{_fmt(row['shadow'].get('candidate_rmse'))}；动作 `{row['action']}`；回退 chunk `{row['monitor'].get('rollback_chunk')}`；候选活跃期逐行输出回退 `{row['monitor'].get('output_fallback_rows')}` 行（全测试反事实越界 `{row['monitor'].get('candidate_invalid_rows_counterfactual')}` 行）。")
        lines.append("- 受控目标偏移并未被 D3 标为 `target_shift`；触发仍来自 covariate 告警与自然信号，不能声称目标漂移诊断正确。E2 T2、独立准入与 E5 回退是可验证的系统路径。")
    stress = [row for row in result["rows"] if row["scenario"] == "controlled_stress"]
    if stress:
        rejected = sorted({row["e3_test"]["rejected_rows"] for row in stress})
        lines.append(f"- 受控 stress 的 E3 行级风险拒绝：{rejected} 行/2488；拒绝行不输出数值，预测可用率与全样本误差分开报告。")
    schema = result.get("feature_schema", {})
    lines.extend(["", "## 证据与边界", "", f"- 单位契约：已知必需特征单位严格检查；显式未知单位：`{', '.join(schema.get('unknown_feature_units', [])) or '—'}`。未知不等于已验证；不用于外部映射。", "- `p3_real_results.json`：完整职责、门控、版本、E3 策略/风险、E4 阈值、E2/E5 选择与外部准备度。", "- `p3_real_detail.csv`：逐运行摘要；`p3_real_summary.csv`：场景汇总。", "- `p3_real_predictions.csv.gz`：逐行目标/预测、版本、E3 动作/风险/接受、受控真值标记。", "- `trace.jsonl`：逐场景真实算子调用（含成功/耗时）；`run_manifest.json`、`test_results.txt`、`run.log`：可追溯运行证据。", f"- 外部准备度：`{result['external_readiness']['status']}`；阻塞项：`{', '.join(result['external_readiness'].get('blockers', [])) or '—'}`。ZJU 未训练、未合并。", "- 这不是跨设备/跨工艺验证，不是字面 LLM 收益，也不把受控事件当作真实故障标签。", ""])
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text("\n".join(lines), encoding="utf-8")
