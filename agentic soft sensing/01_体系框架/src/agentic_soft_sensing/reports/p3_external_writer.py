from pathlib import Path
from typing import Any


def _cell(value: Any) -> str:
    if value is None:
        return "—"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _link(source: dict[str, Any]) -> str:
    return f"[{source['id']}]({source['url']})" if source.get("url") else f"`{source['id']}`"


GATE_DETAILS = {
    "distinct_assets": "源与目标必须为不同资产；同一资产的时间块不构成跨设备证据。",
    "process_identity": "必须识别工艺类型，以区分跨设备与跨工艺。",
    "target_semantics": "需有显式证据验证目标语义；相似列名或未经验证的相同 ID 不够。",
    "target_units": "双方目标单位必须已知且相同，或有明确且验证过的转换。",
    "feature_mapping": "共享特征需达到配置阈值，并验证语义、单位和测点；名称本身不够。",
    "sensor_timestamp_semantics": "双方传感器时间戳含义与可用时间必须验证；不能把假设当作事实。",
    "label_release_protocol": "双方需实际实验室发布时间，或明确批准的因果可用性协议。",
    "timezone": "双方时区必须已知，使用 IANA/UTC 或明确偏移。",
    "horizon_alignment": "双方预测时域须为正数且对齐，或提供明确转换协议。",
    "minimum_rows": "外部目标数据需满足最少行数，之后才能时间切分。",
    "chronology": "时间戳必须唯一且按时间排序。",
    "file_integrity": "目标原始文件哈希必须匹配；若提供源审计，源哈希也须匹配。",
    "license": "目标许可必须已知并明确允许研究使用；不代表商业许可。",
    "former_si_if_used": "若使用历史标签特征，必须验证构造与因果可用性。",
}


def write_p3_external_report(path: Path, result: dict[str, Any]) -> None:
    cfg = result["config"]; gate = result["gate"]
    feature_check = next((item for item in gate.get("checks", []) if item["check"] == "feature_mapping"), {})
    verified_count = (feature_check.get("evidence") or {}).get("verified_features", 0)
    lines = [
        "# P3-B：真实外部验证准备与证据清单", "",
        f"- 证据类型：`{cfg['evidence_kind']}`。源：`{cfg['source_dataset']}`；目标：`{cfg['target_dataset']}`。",
        f"- 门控状态：`{gate['status']}`；执行授权：`{gate['execution_authorized']}`；跨设备运行：`{result['cross_device_run']}`；跨工艺运行：`{result['cross_process_run']}`。",
        f"- 阻塞项：{', '.join(gate.get('blockers', [])) or '—'}；警告：{', '.join(gate.get('warnings', [])) or '—'}。",
        "- 本命令只做公开证据整理、原始数据审计和门控；即使门控未来通过，它本身也不训练、不合并、不执行外部实验。", "",
        "## 门控与已验证事实", "",
        "| 检查 | 状态 | 必需 | 说明 |", "|---|---|---|---|",
    ]
    for item in gate.get("checks", []):
        lines.append(f"| `{item['check']}` | `{item['status']}` | {'是' if item['required'] else '否'} | {_cell(GATE_DETAILS.get(item['check'], item['detail']))} |")
    lines.extend(["", "| 结论 | 状态 | 说明 | 证据 ID |", "|---|---|---|---|"])
    for finding in cfg["findings"]:
        lines.append(f"| `{finding['id']}` | `{finding['status']}` | {_cell(finding['detail'])} | {', '.join(finding.get('evidence', []))} |")
    lines.extend(["", "## 公开/本地证据", "", "| 证据 | 类型 | 发现 | 本地定位 |", "|---|---|---|---|"])
    for source in cfg["sources"]:
        local = ", ".join(f"`{source[key]}`" for key in ("local", "dictionary", "manifest") if source.get(key)) or "—"
        lines.append(f"| {_link(source)} | `{source['kind']}` | {_cell(source['finding'])} | {local} |")
    lines.extend(["", "## 候选特征（不是验证映射）", "", f"- 配置阈值：至少 {cfg['minimum_shared_features']} 个已验证共享特征；门控实际计数：{verified_count}。以下仅为按名称提出的调查候选，不进入 `verified_feature_mapping`。", "", "| Mendeley | ZJU | 状态 | 未解决问题 |", "|---|---|---|---|"])
    for candidate in cfg["feature_candidates"]:
        lines.append(f"| {_cell(candidate.get('source_feature'))} | {_cell(candidate.get('target_feature'))} | `{candidate['status']}` | {_cell(candidate['reason'])} |")
    lines.extend(["", "## 开放问题 / 待确认材料", "", "| 项目 | 负责人 | 需要提供 | 对应门控 |", "|---|---|---|---|"])
    for action in cfg["actions"]:
        lines.append(f"| `{action['id']}` | {_cell(action['owner'])} | {_cell(action['request'])} | {', '.join(action.get('required_for', []))} |")
    lines.extend(["", "## 证据边界", "", "- ZJU 与 Mendeley 的目标均已能识别为铁水硅含量；这只验证目标种类，不验证单位、采样/化验口径或发布时间。", "- ZJU `Fomer SI` 不是上一行 `SI`，也不等于当前 `SI`；未验证构造/可用性，默认排除。", "- Mendeley `latest__R` / `mean6h__R` 的单位仍显式未知；不能将文章中的描述直接当作数值单位或比例基准。", "- 标签延迟 0/120 分钟仅是 Mendeley 单资产实验假设；不能推断为 ZJU 的发布时间。两套数据不能直接合并。", "- 不声称跨设备或跨工艺泛化；也没有配置字面 LLM 对照。", ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
