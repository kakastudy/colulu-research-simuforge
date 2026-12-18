# 原稿 Table 1–6：研究映射、数据、能力、基线与证据

这些表是原稿 §10 的交付映射；表中“支持”不等于现场或跨设备验证。

## Table 1. 研究问题、能力模块与贡献

| 研究问题 | 能力模块 | 可否定假设 | 当前证据与边界 |
|---|---|---|---|
| RQ1 模型/算子理解与迁移 | Model Understanding / Transfer / Registry | H1–H2 | E1 检索 M4=M5；v2 迁移 A0=T1，T0 在有标签条件显著更差；无跨设备 |
| RQ2 缺失/异构适配 | Adaptation / feature knowledge / rejection | H3–H4 | E3 M7 有限输出=KNN；v2 20% 补齐；拒绝风险有反例 |
| RQ3 可验证智能 | Diagnosis / Evaluation / operators | H5–H6 | E4 D3 受控 F1 约 .563；U3 压力覆盖低于 90%；无真实故障标签 |
| RQ4 受约束生命周期 | Lifecycle / independent admission / rollback | H7–H8 | 独立门控新增运行约束；E5/E6 S3 强；v2 10 keep/4 rollback，非现场部署 |

## Table 2. 数据集、变量与标签可用性

| 数据 | 范围/用途 | 时间与标签 | 当前状态 |
|---|---|---|---|
| Mendeley | 单资产高炉；16,585 个共用目标；59 个特征，必需特征 57/59 单位已知 | 60 分钟预测；0/120 分钟标签延迟均为假设；历史 70/15/15 与 v2 四分/三折分别标注 | 已运行 E1–E6、P3、v2；不是跨设备/跨工艺 |
| ZJU | 另一公开高炉数据；4,388 行；仅原始审计 | 目标种类已识别为 Si；单位、共享测点、传感器时间、标签发布、时区、时域未验证 | 外部验证阻塞；未训练、未合并 |
| 合成领域 | blast_like / fermentation_like；10 场景×3 种子×10 基础变体=600；另 20 次 holdout A0_optimized，共 620 | 人工契约与已知动作真值 | 仅机制/动作测试，不是工业预测性能 |

## Table 3. 模型/算子能力画像字段

| 字段组 | 实现 | 验证/边界 |
|---|---|---|
| 身份与接口 | model_id、version、model_type、target、unit、horizon、feature_set | Registry 兼容性检查；单位未知字段不自动通过 |
| 依赖与语义 | feature_names、feature_units、feature_semantics、process groups | Mendeley `latest__R`/`mean6h__R` 单位未知；不伪造 |
| 域与授权 | training_domain、applicability_domain、asset_id、process、authorization | 不同资产/工艺未经授权拒绝；外部就绪另行门控 |
| 能力与约束 | transfer_capability、capability_evidence、runtime、constraints | 能力声明不等于实测泛化；运行约束新增 p95 wall/CPU/RSS |

## Table 4. 迁移与缺失适应基线

| 组件 | 固定/强基线 | 自适应/消融 | 别名与边界 |
|---|---|---|---|
| 迁移 | T0 从头、T1 直传、T2 微调、T3 对齐、T4 CORAL | legacy A0、A0_conservative、A0_optimized、A1、A3、A8 | A3 固定直传；v2 A0 优化与 T1 在 holdout 并列 |
| 缺失 | M1 Median、M2 KNN、M3_mice（原 E3 MICE） | A0、A2 无特征知识、A4 固定 Median、A8 规则 | M3_label_history 是旧 E6 别名，不是 MICE；A0 不选择 MICE |
| 生命周期 | S0 静态、S3 在线、S4 影子、S5 门控 | A0、A5 无门控、A7 无回退、A8 规则 | 历史 E6 A0、v2 反馈 A0、P3 真实策略分开报告 |

## Table 5. 综合实验结果

| 实验 | 主要结果 | 不可声称 |
|---|---|---|
| E1 | M4/M5 检索精确集合/F1/拒绝均 1.0；M1 0.1/0.233/0.3 | 不归因于 LLM；无独立专家标注 |
| E2/v2 迁移 | A0 与 T1 holdout 30/30 并列；相对 T0 8/8 有标签条件显著 | 无跨设备迁移；T0 0% 不可用 |
| E3/v2 缺失 | 历史 M7 有限输出=KNN，656,832 对差为 0；v2 A0 与 KNN holdout 120/120 并列 | 拒绝风险不普遍更好；全折局部显著不等于独立 holdout 收益 |
| E4 | D3 F1 .5632/.5636；U3 clean 覆盖 .9289/.9333，stress .8581/.8550 | 诊断真值为受控事件；压力覆盖低于 90% |
| E5/E6 | S3 在线在历史 4/4 条件低于 A0；S5 低于 S4 但通常不优于 S0 | 不能声称 A0 普遍最优或现场安全 |
| v2 回放 | 14 次：10 keep/4 rollback；最终 RMSE 未优于稳定基线；运行阈值均通过 | 不是开发反馈策略已回放；无真实人工审批 |

## Table 6. 消融、泛化与效率

| 合成变体 | 任务成功 | 不安全动作 | 下游可用率 |
|---|---|---|---|
| A0_full | 100.00% | 0.00% | 80.00% |
| A0_optimized | 100.00% | 0.00% | 80.00% |
| A1_no_capability | 70.00% | 0.00% | 80.00% |
| A2_no_feature_knowledge | 100.00% | 0.00% | 80.00% |
| A3_no_transfer_agent | 70.00% | 0.00% | 80.00% |
| A4_no_adaptation_agent | 100.00% | 0.00% | 80.00% |
| A5_no_gate | 70.00% | 30.00% | 80.00% |
| A6_no_uncertainty | 100.00% | 0.00% | 80.00% |
| A7_no_rollback | 90.00% | 10.00% | 80.00% |
| A8_rules | 100.00% | 0.00% | 80.00% |
| A9_planning_only | — | — | 0.00% |

A9 为 N/A，不是 0%；A8 为强规则，E6 历史 A8 是规则代理，不是字面 LLM。E6 历史算子成本与 v2 候选运行门控分开；后者本轮 14/14 低于 5 ms/行，进程峰值 RSS 337.7 MB（非候选独占）。

来源：[性能报告](PERFORMANCE_REPORT.md)、[标准化指标](performance_metrics.csv)、[holdout 统计](holdout_statistics.csv)、[运行约束](runtime_audit.csv)、[历史 E6](../phase6/e6_results.json)、[v2 聚焦](../agentic_v2/agentic_real_focused_results.json)、[v2 回放](../agentic_v2/agentic_real_replay_results.json)。
