from pathlib import Path
from typing import Any


def _rate(value):
    return "—" if value is None else f"{value:.2%}"


def _fmt(value, digits=4):
    return "—" if value is None else f"{value:.{digits}f}"


def write_p3_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]; external = result["external_readiness"]
    lines = [
        "# P3：体系集成、通用性与外部验证准备度", "",
        "## 回溯研发目标", "",
        "原始方案 §1、§3、§11、§12、§14 的研究对象是 **Agentic Soft Sensing System**，不是单个高炉预测模型。Agent 负责理解、规划、协调与解释；专业算法负责可验证计算；独立验证层负责准入、约束与回退。高炉是首个工业案例。", "",
        "| 原方案要求 | 当前状态 | P3 处理 |", "|---|---|---|",
        "| 六类职责 Agent | E1–E6 主要是分离实验；原编排器仅记录阶段 | P3 实现 Model Understanding、Transfer、Adaptation、Diagnosis、Evaluation、Lifecycle 六个职责模块并串成闭环 |",
        "| 通用模型/算子契约 | Registry 原先硬编码 `last_si`/`si_mean_3` 单位检查 | 改为 manifest 声明 `feature_units`/`feature_semantics`；支持任意特征名与进程契约 |",
        "| 独立验证与回退 | E5/E6 已有离线受控验证 | P3 将同一独立门控与版本管理接入统一工作流 |",
        "| 外部跨设备/跨工艺 | E6 仅 ZJU 准备度审计 | P3 增加 fail-closed 外部门控；不满足协议则不训练/不合并 |",
        "| 历史经验与知识反馈 | 主要为实验结果文件 | P3 输出结构化知识台账，标注证据类型；合成案例不等于真实工艺知识 |",
        "| 字面 LLM 对照 | 未配置 | 继续标记未运行；不把确定性职责模块称为 LLM 收益 |", "",
        "## P3-A：合成系统契约基准（非外部验证）", "",
        f"- 领域：{', '.join(item['domain_id'] for item in cfg['domains'])}；均为合成契约夹具，不是两台真实设备或跨工艺证据。",
        f"- 场景：{len(cfg['scenarios'])}；种子：{', '.join(map(str, cfg['seeds']))}；模式：{', '.join(cfg['modes'])}；共 {len(result['rows'])} 次运行。",
        "- `coordinated`：六职责模块、专业数值工具、独立准入、版本与回退。`fixed_rule`：漂移→候选、有限输出→部署，不检查独立准入或回退；这是安全消融，不是强规则基线或 LLM 比较。", "",
        "| 模式 | 任务成功率 | 不安全部署率 | 预测可用率 | 门控拒绝 | 回退 | 平均工具调用 | 平均耗时 s |", "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in result["summary"]:
        lines.append(f"| {row['mode']} | {_rate(row['task_success'])} | {_rate(row['unsafe_action'])} | {_rate(row['prediction_available'])} | {row['gate_rejections']} | {row['rollbacks']} | {_fmt(row['mean_tool_calls'], 2)} | {_fmt(row['mean_elapsed_seconds'], 4)} |")
    lines += ["", "| 领域 | 场景 | coordinated 动作 | fixed_rule 动作 | 预期动作 | coordinated 成功 |", "|---|---|---|---|---|---:|"]
    for domain in cfg["domains"]:
        for scenario in cfg["scenarios"]:
            subset = [row for row in result["rows"] if row["domain"] == domain["domain_id"] and row["scenario"] == scenario["id"]]
            coordinated = next(row for row in subset if row["mode"] == "coordinated")
            fixed = next(row for row in subset if row["mode"] == "fixed_rule")
            success = sum(row["task_success"] for row in subset if row["mode"] == "coordinated") / sum(row["mode"] == "coordinated" for row in subset)
            lines.append(f"| {domain['domain_id']} | {scenario['id']} | {coordinated['action']} | {fixed['action']} | {scenario['expected_action']} | {_rate(success)} |")
    lines += ["", "## P3-B：真实外部验证门控", "", f"- 状态：`{external['status']}`；是否授权外部训练：`{external['execution_authorized']}`；跨设备运行：`{external['cross_device_run']}`；跨工艺运行：`{external['cross_process_run']}`。", f"- 阻塞项：{', '.join(external.get('blockers', [])) or '—'}。", f"- 警告项：{', '.join(external.get('warnings', [])) or '—'}。", "", "| 检查 | 状态 | 必需 | 说明 |", "|---|---|---|---|"]
    for item in external.get("checks", []):
        lines.append(f"| {item['check']} | {item['status']} | {'是' if item['required'] else '否'} | {item['detail']} |")
    lines += ["", "- ZJU 仍仅审计；不把 Mendeley 同设备时间迁移或合成夹具当作跨设备/跨工艺证据。目标种类已由公开论文/仓库证据识别为铁水硅含量，但不验证单位、采样口径或发布时间。", "- 真实外部验证需要：设备身份、目标语义/单位、共享特征与测点/单位映射、时间戳语义、标签发布协议、时区、预测时域、许可及哈希。若使用 `Fomer SI`，还须验证其构造与可用性。", "", "## 体系贡献与限制", "", "- 新增的是可复用的系统入口、职责分离、契约检查、独立门控、版本/回退和结构化知识反馈；不是新的高炉预测模型。", "- 合成夹具证明接口与闭环可跨不同目标/特征名/单位配置运行，不证明真实工艺泛化。", "- 固定规则是故意弱化的安全消融；不能据此声称 Agent 或 LLM 普遍优于强规则/传统算法。", "- 真实 LLM 对照仍未配置；关键数值计算与准入不交给 LLM。", "", "## 产物", "", "- `p3_results.json`：完整配置、外部门控、逐次运行、角色轨迹、版本与知识反馈。", "- `p3_system_detail.csv` / `p3_system_summary.csv` / `p3_scenario_summary.csv` / `p3_domain_summary.csv`：系统契约基准。", "- `p3_external_checks.csv`：外部验证前置条件。", "- `p3_knowledge.csv`：带证据类型标记的合成反馈台账。", "- `run_manifest.json` / `trace.jsonl` / `test_results.txt`：复现与审计；trace 逐场景记录实际算子调用。", "", "## 下一步", "", "1. 先补齐真实外部数据的语义与时间协议；门控通过后才实施跨设备/跨工艺实验。证据清单：`reports/p3_external/P3_EXTERNAL_READINESS.md`。", "2. E2/E3/E4/E5 既有算法已接到同一系统入口并在 Mendeley 单设备上运行；见 `reports/p3_real/P3_REAL_REPORT.md`，不等于外部验证。", "3. 如需字面 LLM 对照，注入客户端并与强规则、专业工具及无 Agent 消融公平比较。", ""]
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text("\n".join(lines), encoding="utf-8")
