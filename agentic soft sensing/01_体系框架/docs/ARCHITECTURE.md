# 六层体系架构与当前实现映射

初始目标是完整 Agentic Soft Sensing 系统，不是单一模型。Foundation、Transfer、Adaptation、Intelligence、Lifecycle 与 E6 已完成；P3-A 新增六职责统一入口与合成跨配置契约验证；P3 真实数据入口已复用 E2–E5 算法并在 Mendeley 单设备上运行。v2 进一步增加结构化规划、执行反馈、独立模块消融与开发/holdout 反馈优化，详见 `AGENTIC_V2.md`。真实外部泛化仍未声称完成。

| 原方案层 | 当前实现 | 后续阶段 |
|---|---|---|
| Layer 1 Application | Mendeley 单设备高炉基准；ZJU 外部来源审计 | P3 跨设备/跨工艺验证 |
| Layer 2 Agentic Orchestration | `DeterministicWorkflow`、`TraceRecorder`；E1–E6 确定性规划器；P3 `SystemWorkflow` 串联六职责模块；可选 LLM 未配置 | 真实算法已接入 `RealTools`；字面 LLM 对照单独开展 |
| Layer 3 Soft Sensor Intelligence | 因果特征、能力检查、迁移、缺失策略、风险–覆盖率、特征稳定性、诊断、区间/概率、漂移监控；P3 角色接口 | 外部数据验证与真实故障标签 |
| Layer 4 Models & Operators | 5 个基线、30 个算子、统一模型接口；P3 可注入 `ToolProvider` | 外部工具/能力画像扩展 |
| Layer 5 Data & Knowledge | 数据加载、审计、语义、来源/许可、注册表、训练重要性、冗余关系、事件真值；P3 合成知识台账 | 经过专家/现场验证的工艺知识与历史经验 |
| Layer 6 Execution & Verification | 因果边界、输出门控、独立准入、影子、进程沙箱、版本指纹、回退；P3 外部门控与合成失败注入 | 真实部署安全系统与外部验证仍未实现 |

## 历史闭环（Phase 1–5）

`数据审计 → 注册表验证 → 因果特征 → 时间切分 → 训练专用预处理 → 基线/迁移/缺失/诊断/生命周期实验 → 影子评估 → 独立准入 → 版本发布 → 监控/回退 → 评估与审计`

这不是完整现场部署系统的完成声明；它是可复现的离线受控闭环。S4/S5 为确定性规划器，不是 LLM。

## 核心边界

- Agent 不直接计算预测值或批准部署；专业算法执行计算，独立验证层检查证据。
- E5 候选训练、影子、在线更新与回退监控只使用已发布标签；事后反事实评价不参与实时决策。
- 输出安全层逐行回退到物理投影后的稳定基线；原始基线与越界率另行保存。
- 沙箱为进程隔离、超时与地址空间上限，不是对恶意代码的安全边界。
- E3 M7 与 KNN 相同；E4 O2/O3 相同；E5 S5 相对 S4 更低但通常未优于 S0，不能据此声称 LLM 或 Agent 普遍增益。
- E6 A9 仅生成计划、不执行专业算子，数值下游不可用；A8 字面 LLM 对照未配置，规则代理不能解释为 LLM 收益。

## P3 统一入口

`SystemWorkflow` 按 `Model Understanding → Diagnosis → Adaptation → Transfer → Evaluation → Lifecycle` 串联职责模块。它不让 Agent 批准部署；独立 `AdmissionGate` 与 `LifecycleManager` 执行准入/回退。`ToolProvider` 有两种实现：`NumericalTools` 保留合成契约/固定规则回归；`RealTools` 复用 E2 迁移、E3 分组缺失/规划、E4 D3/不确定性、E5 候选/影子/准入/因果监控/回退。真实入口仅使用 Mendeley 单设备时间切分，外部 ZJU 仍阻塞。
