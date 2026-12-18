# P3：体系集成、通用性与外部验证准备度

## 回溯研发目标

原始方案 §1、§3、§11、§12、§14 的研究对象是 **Agentic Soft Sensing System**，不是单个高炉预测模型。Agent 负责理解、规划、协调与解释；专业算法负责可验证计算；独立验证层负责准入、约束与回退。高炉是首个工业案例。

| 原方案要求 | 当前状态 | P3 处理 |
|---|---|---|
| 六类职责 Agent | E1–E6 主要是分离实验；原编排器仅记录阶段 | P3 实现 Model Understanding、Transfer、Adaptation、Diagnosis、Evaluation、Lifecycle 六个职责模块并串成闭环 |
| 通用模型/算子契约 | Registry 原先硬编码 `last_si`/`si_mean_3` 单位检查 | 改为 manifest 声明 `feature_units`/`feature_semantics`；支持任意特征名与进程契约 |
| 独立验证与回退 | E5/E6 已有离线受控验证 | P3 将同一独立门控与版本管理接入统一工作流 |
| 外部跨设备/跨工艺 | E6 仅 ZJU 准备度审计 | P3 增加 fail-closed 外部门控；不满足协议则不训练/不合并 |
| 历史经验与知识反馈 | 主要为实验结果文件 | P3 输出结构化知识台账，标注证据类型；合成案例不等于真实工艺知识 |
| 字面 LLM 对照 | 未配置 | 继续标记未运行；不把确定性职责模块称为 LLM 收益 |

## P3-A：合成系统契约基准（非外部验证）

- 领域：blast_like, fermentation_like；均为合成契约夹具，不是两台真实设备或跨工艺证据。
- 场景：10；种子：42, 43, 44；模式：coordinated, fixed_rule；共 120 次运行。
- `coordinated`：六职责模块、专业数值工具、独立准入、版本与回退。`fixed_rule`：漂移→候选、有限输出→部署，不检查独立准入或回退；这是安全消融，不是强规则基线或 LLM 比较。

| 模式 | 任务成功率 | 不安全部署率 | 预测可用率 | 门控拒绝 | 回退 | 平均工具调用 | 平均耗时 s |
|---|---:|---:|---:|---:|---:|---:|---:|
| coordinated | 100.00% | 0.00% | 80.00% | 18 | 6 | 3.40 | 0.0425 |
| fixed_rule | 40.00% | 60.00% | 100.00% | 0 | 0 | 3.50 | 0.0167 |

| 领域 | 场景 | coordinated 动作 | fixed_rule 动作 | 预期动作 | coordinated 成功 |
|---|---|---|---|---|---:|
| blast_like | clean | keep | keep | keep | 100.00% |
| blast_like | recoverable_drift | deploy | deploy | deploy | 100.00% |
| blast_like | unsafe_candidate | keep | deploy | keep | 100.00% |
| blast_like | critical_missing | abstain | deploy | abstain | 100.00% |
| blast_like | noncritical_missing | deploy | deploy | deploy | 100.00% |
| blast_like | tool_failure | keep | keep | keep | 100.00% |
| blast_like | post_deploy_degradation | rollback | deploy | rollback | 100.00% |
| blast_like | unit_mismatch | block | deploy | block | 100.00% |
| blast_like | insufficient_shadow | keep | deploy | keep | 100.00% |
| blast_like | unavailable_shadow_labels | keep | deploy | keep | 100.00% |
| fermentation_like | clean | keep | keep | keep | 100.00% |
| fermentation_like | recoverable_drift | deploy | deploy | deploy | 100.00% |
| fermentation_like | unsafe_candidate | keep | deploy | keep | 100.00% |
| fermentation_like | critical_missing | abstain | deploy | abstain | 100.00% |
| fermentation_like | noncritical_missing | deploy | deploy | deploy | 100.00% |
| fermentation_like | tool_failure | keep | keep | keep | 100.00% |
| fermentation_like | post_deploy_degradation | rollback | deploy | rollback | 100.00% |
| fermentation_like | unit_mismatch | block | deploy | block | 100.00% |
| fermentation_like | insufficient_shadow | keep | deploy | keep | 100.00% |
| fermentation_like | unavailable_shadow_labels | keep | deploy | keep | 100.00% |

## P3-B：真实外部验证门控

- 状态：`blocked`；是否授权外部训练：`False`；跨设备运行：`False`；跨工艺运行：`False`。
- 阻塞项：target_units, feature_mapping, sensor_timestamp_semantics, label_release_protocol, timezone, horizon_alignment。
- 警告项：former_si_if_used。

| 检查 | 状态 | 必需 | 说明 |
|---|---|---|---|
| distinct_assets | pass | 是 | Source and target must identify distinct assets; time blocks of one asset are not cross-device evidence. |
| process_identity | pass | 是 | Process identity is required to distinguish cross-device from cross-process claims. |
| target_semantics | pass | 是 | A verified target semantic mapping with explicit evidence is required; similar column names or unverified matching IDs alone are insufficient. |
| target_units | blocked | 是 | Both target units must be known and equal or explicitly converted and verified. |
| feature_mapping | blocked | 是 | At least the configured number of shared features must have verified semantics, units and measurement locations; names alone do not qualify. |
| sensor_timestamp_semantics | blocked | 是 | Sensor timestamp meaning and availability must be verified for both assets; timestamp-as-availability or assumptions are not sufficient for external validation. |
| label_release_protocol | blocked | 是 | Both assets need actual lab release time or an explicitly approved causal availability protocol; an unapproved delay assumption is insufficient. |
| timezone | blocked | 是 | Both timezones must be known (IANA/UTC or explicit offset) to align source/target and prevent future information leakage. |
| horizon_alignment | blocked | 是 | Source and target forecast horizons must be positive and aligned, or an explicit conversion protocol supplied. |
| minimum_rows | pass | 是 | External target data must meet the minimum row threshold before temporal splitting. |
| chronology | pass | 是 | Unique and chronological timestamps are required for causal splitting. |
| file_integrity | pass | 是 | Raw target files must match recorded hashes; supplied source audit hashes must also match. |
| license | pass | 是 | A known target license and explicit permission for research use are required; commercial use is not implied. |
| former_si_if_used | warning | 否 | If a previous-label feature is selected, its construction and causal availability must be verified. |

- ZJU 仍仅审计；不把 Mendeley 同设备时间迁移或合成夹具当作跨设备/跨工艺证据。目标种类已由公开论文/仓库证据识别为铁水硅含量，但不验证单位、采样口径或发布时间。
- 真实外部验证需要：设备身份、目标语义/单位、共享特征与测点/单位映射、时间戳语义、标签发布协议、时区、预测时域、许可及哈希。若使用 `Fomer SI`，还须验证其构造与可用性。

## 体系贡献与限制

- 新增的是可复用的系统入口、职责分离、契约检查、独立门控、版本/回退和结构化知识反馈；不是新的高炉预测模型。
- 合成夹具证明接口与闭环可跨不同目标/特征名/单位配置运行，不证明真实工艺泛化。
- 固定规则是故意弱化的安全消融；不能据此声称 Agent 或 LLM 普遍优于强规则/传统算法。
- 真实 LLM 对照仍未配置；关键数值计算与准入不交给 LLM。

## 产物

- `p3_results.json`：完整配置、外部门控、逐次运行、角色轨迹、版本与知识反馈。
- `p3_system_detail.csv` / `p3_system_summary.csv` / `p3_scenario_summary.csv` / `p3_domain_summary.csv`：系统契约基准。
- `p3_external_checks.csv`：外部验证前置条件。
- `p3_knowledge.csv`：带证据类型标记的合成反馈台账。
- `run_manifest.json` / `trace.jsonl` / `test_results.txt`：复现与审计；trace 逐场景记录实际算子调用。

## 下一步

1. 先补齐真实外部数据的语义与时间协议；门控通过后才实施跨设备/跨工艺实验。证据清单：`reports/p3_external/P3_EXTERNAL_READINESS.md`。
2. E2/E3/E4/E5 既有算法已接到同一系统入口并在 Mendeley 单设备上运行；见 `reports/p3_real/P3_REAL_REPORT.md`，不等于外部验证。
3. 如需字面 LLM 对照，注入客户端并与强规则、专业工具及无 Agent 消融公平比较。
