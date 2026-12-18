from pathlib import Path
from typing import Any


def _rate(value):
    return "—" if value is None else f"{value:.2%}"


def _seconds(value):
    return "—" if value is None else f"{value:.3f}"


def _count(value):
    return "—" if value is None else str(value)


def write_llm_benchmark_report(path: Path, result: dict[str, Any]) -> None:
    llm = result["llm"]
    summary = llm["summary"]
    cfg = result["config"]
    contract = result.get("prompt_contract", {})
    probe = result.get("probe") or {}
    lines = [
        "# 字面 LLM 算子选择对照", "",
        f"- 运行 ID：`{result['run_id']}`",
        f"- 服务：`{cfg['base_url']}`；模型：`{cfg['model']}`；提供方协议：OpenAI-compatible。",
        f"- 连通性探针：{probe.get('status', '未在本次命令中运行；见独立 probe.json（如有）')}；期望响应：{probe.get('probe_expected_response', '—')}；时延：{_seconds(probe.get('elapsed_seconds'))} 秒。",
        "- 范围：8 个合成算子任务；只发送任务描述、结构化状态及本地可执行工具集的通用算子契约，不发送工业数据行、标签或报告。",
        f"- 候选范围：{', '.join(contract.get('benchmark_tools', [])) or '见 JSON / 配置'}。不提供期望算子；只选择主算子，依赖及要求的输出验证由本地展开。",
        "- 对照：A0 确定性能力规划、A8 固定规则、A9 仅规划、A8_literal_llm 字面模型；专业工具在本地执行，LLM 不直接计算数值或批准部署。",
        f"- 任务 {summary['tasks']}；完成 {summary['completed']}；错误 {summary['errors']}；无效选择 {summary['invalid_selections']}；计划正确 {summary['plan_correct']}；工具执行成功率 {_rate(summary['execution_success_rate'])}。",
        f"- 计划正确率 {_rate(summary['plan_correct_rate'])}；平均规划时延 {_seconds(summary['mean_planning_seconds'])} 秒（含失败请求与重试等待）；报告 token 总数 {_count(summary.get('total_tokens'))}（服务报告用量的任务数 {_count(summary.get('usage_reported_tasks'))}）。", 
        f"- HTTP 请求尝试 {_count(summary.get('request_attempts'))} 次；重试等待 {_seconds(summary.get('retry_wait_seconds'))} 秒。", "",
        "## 与原有基线对照", "", "| 变体 | 计划正确 | 工具执行成功 | 依赖完整 | 平均规划 s | 平均工具执行 s |", "|---|---:|---:|---:|---:|---:|",
    ]
    for variant in ("A0_full", "A8_rules", "A9_planning_only"):
        rows = [row for row in result["deterministic"] if row["variant"] == variant]
        count = len(rows)
        if not count:
            continue
        lines.append(f"| {variant} | {_rate(sum(row['plan_correct'] for row in rows) / count)} | {_rate(sum(row['execution_success'] for row in rows) / count)} | {_rate(sum(row['dependency_complete'] for row in rows) / count)} | {_seconds(sum(row['planning_seconds'] for row in rows) / count)} | {_seconds(sum(row['operator_execution_seconds'] for row in rows) / count)} |")
    literal_rows = llm["literal_comparison"]
    dependency = sum(row.get("dependency_complete", False) for row in literal_rows) / len(literal_rows) if literal_rows else None
    tool_seconds = sum(row.get("operator_execution_seconds", 0.0) for row in literal_rows) / len(literal_rows) if literal_rows else None
    lines.append(f"| A8_literal_llm | {_rate(summary['plan_correct_rate'])} | {_rate(summary['execution_success_rate'])} | {_rate(dependency)} | {_seconds(summary['mean_planning_seconds'])} | {_seconds(tool_seconds)} |")
    lines += ["", "A9 设计上不执行工具；其 0% 执行成功不表示故障。LLM 的规划时延包含网络往返；确定性规划时延不涉及网络。", "", "## 逐任务结果", "", "| 任务 | LLM 选择 | 期望算子 | 计划正确 | 执行成功 | 状态 | 规划 s |", "|---|---|---|---|---|---|---:|"]
    for row in literal_rows:
        lines.append(f"| {row['task_id']} | {row.get('selected') or '—'} | {', '.join(row['expected'])} | {'是' if row['plan_correct'] else '否'} | {'是' if row.get('execution_success') else '否'} | {row['status']} | {_seconds(row.get('planning_seconds'))} |")
    failures = [row for row in literal_rows if row["status"] != "completed"]
    if failures:
        lines += ["", "## 错误明细", ""]
        for row in failures:
            details = row.get("error_details") or {}
            lines.append(f"- `{row['task_id']}`：`{row.get('error_code')}`；finish_reason=`{details.get('finish_reason')}`；reasoning_content={details.get('has_reasoning_content')}；用量={details.get('usage')}。")
    lines += ["", "## 证据边界", "", "- 这只是算子选择/依赖/本地工具执行的合成基准，不是迁移、缺失适配、诊断或生命周期的 LLM 收益证据。", "- `A8_rules` 是固定规则基线；`A8_literal_llm` 是独立的字面模型对照，不应与 A0 的确定性规划混称。", "- 模型输出只允许选择已注册且当前基准可执行的算子；未知选择不执行。服务错误、无效选择、成本与时延均保留，不能用成功任务替代全部任务。", "- API 密钥仅用于鉴权，不进入提示词、配置、报告、trace 或 manifest；本地 credential 文件应仅当前用户可读。", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
