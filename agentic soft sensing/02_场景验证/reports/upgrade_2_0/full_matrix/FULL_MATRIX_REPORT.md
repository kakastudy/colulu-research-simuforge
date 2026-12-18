# Agentic Soft Sensing 2.0：完整对比与消融实验报告

> 核心仍是搭建可编排、可验证、可迁移、可回退的 Agentic Soft Sensing 体系；模型精度只是体系能力的一部分。

- 运行时间：`2026-12-16T03:07:47.115254+00:00`；后端：`auto`；外部 AutoML：`FLAML 2.8.0`。
- 原始 2.0 外层验证/最终测试标签不参与本轮选择或评价；仅用时间元数据确定原 70% 边界，外层标签在特征构建前剔除。历史报告、论文、博客不覆盖。
- 默认不调用 LLM；工业行/标签不发送。FLAML 只作为外部 AutoML 对照，不是 Agent。

## 1. 体系架构与职责

![体系架构](figures/architecture.svg)

| 角色 | 职责 | 实现边界 |
|---|---|---|
| Orchestrator | 预算、调度、失败安全 | 确定性状态图；不计算指标或绕过门控 |
| Data Intelligence | 契约、时间、标签可用性 | 因果特征与训练/验证隔离 |
| Predictability | 低精度诊断、信息缺口 | 关联与残差只形成假设 |
| Feature Discovery | 时滞、滚窗、差分、工艺算子 | 版本化、训练排序、验证选择 |
| Model Architect | 固定、人工、FLAML、Agent 候选 | 数值计算由确定性工具执行 |
| Process Knowledge | 语义、单位、约束、灰箱 | 工业因果未验证 |
| Adaptation | 直传→输入适配→特征重构→模型适配→重建→拒绝 | 跨设备授权缺失则拒绝 |
| Runtime | 延迟标签、漂移、影子、回退 | 受控事件，不是现场安全证据 |
| Independent Validator | 最后执行；准入、冻结测试、失败保持 | 不能由规划器关闭，最多 `shadow_only` |

能力资产统一为 `Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence`；模型、特征、算子、知识、策略分别记录版本与证据。

端到端演示：实际后端 `langgraph`，角色轨迹 10 步，选择 `hypothesis_driven`，门控 `shadow_only`。注入特征工具失败后，独立验证器仍执行并返回 `keep_baseline`；后续角色被跳过。

## 2. 新方案覆盖矩阵

| 实验 | 执行状态 | 对照/消融范围 |
|---|---|---|
| E1 | `executed` | known-truth + real nested diagnosis；fixed_rules, statistical, agent_hybrid, known_truth |
| E2 | `executed` | real nested; raw/base, manual, training-ranked automatic, Agent union；base, manual, automatic, agent |
| E3 | `executed` | real nested; fixed, manual, external FLAML, Agent, fixed rules；fixed_pls, fixed_rf, manual, FLAML, agent, fixed_rules |
| E4 | `executed` | synthetic known equation + regime; real process feature comparison retained；raw, data_lag, process_feature, constrained, graybox_oracle |
| E5 | `executed` | steady/load/phase/drift/abrupt/recovery + routing；global, fixed_multimodel_oracle, S3_online_residual, drift_retrain, dynamic_router |
| E6 | `executed` | synthetic T1/T2/T3/T4/T0/KNN + real controlled missing/reconstruction；T1_direct, T2_fine_tune, T3_feature_alignment, T4_CORAL, T0_from_scratch, M2_KNN, capability_planner |
| E7 | `executed` | synthetic delays + real nested controlled wrong update；static, S3_online_residual, ungated, shadow_only, gated |
| E8 | `executed` | synthetic module ablations + real nested A0–A9；A0, A1, A2, A3, A4, A5, A6, A7_FLAML, A8_fixed_rules, A9_no_agent |
| architecture | `executed` | 9 roles + capability asset tool; normal and failure path；local, langgraph, mandatory_validator |
| real_cross_device | `blocked` | external heterogeneous asset: units, shared feature mapping, timestamps, release protocol and authorization；not_executed |
| real_cross_process | `blocked` | external process: process/target semantics and authorization not available；not_executed |
| real_field_runtime | `not_executed` | field regime labels, production approval and long-term runtime not available；controlled_simulation_only |

真实跨设备/跨工艺、现场工况标签、生产审批与长期运行仍未验证；不能用同设备时间 holdout 或仿真替代。

## 3. 数据隔离与预算

- 原始 70/15/15 切分保留；先仅用时间元数据计算共同目标，再在特征构建前剔除外层标签。本轮只使用原始 70% 训练段，两个扩展窗口折的 holdout 互不重叠且均晚于各自训练/验证。
- 每折只用训练集做特征排序/预处理，用内层验证选择；holdout 仅评价冻结候选。原始外层验证与最终测试不参与新一轮选择。
- 真实树模型与 FLAML 使用种子 42/43/44；FLAML 每次 8 秒，估计器 `lgbm/rf/extra_tree`，用内层验证选择，`retrain_full=False`；外部搜索不访问 holdout。
- 合成 E1/E4–E8 使用 holdout 种子 101/102/103；合成 FLAML 每次 4 秒，预算明确记录。

## 4. 真实 E2/E3/E8：嵌套对照

| 延迟 | 折 | 固定最强 | A0 Agent | A7 FLAML | A8 固定规则 | A9 固定 PLS | A0 门控 |
|---:|---|---|---:|---:|---:|---:|---|
| 0 | fold1 | `fixed_rf` | 0.2657 | 0.2589 | 0.2748 | 0.1640 | `shadow_only` |
| 0 | fold2 | `fixed_persistence` | 0.1112 | 0.0949 | 0.0926 | 0.1001 | `keep_baseline` |
| 120 | fold1 | `fixed_rf` | 0.2738 | 0.2745 | 0.2860 | 0.2152 | `shadow_only` |
| 120 | fold2 | `fixed_persistence` | 0.1328 | 0.1006 | 0.1004 | 0.1117 | `keep_baseline` |

| 延迟 | 折 | A1 无诊断 | A2 无特征发现 | A3 无模型搜索 | A4 无工艺知识 | A5 无验证器 | A6 无迁移规划 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | fold1 | 0.2745 | 0.2745 | 0.1651 | 0.2745 | 0.2657 | 0.2674 |
| 0 | fold2 | 0.1112 | 0.1112 | 0.0999 | 0.1112 | 0.0999 | 0.1112 |
| 120 | fold1 | 0.2871 | 0.2871 | 0.2129 | 0.2842 | 0.2738 | 0.2745 |
| 120 | fold2 | 0.1328 | 0.1328 | 0.1170 | 0.1328 | 0.1170 | 0.1328 |

A1 使用人工特征但关闭诊断假设；A2 只用基础特征；A3 保留 Agent 特征但固定 Ridge；A4 去掉工艺特征；A5 取消改善门槛但不授权部署；A6 使用与 A0 相同的 E3 选中资产，受控缺失下关闭迁移规划。A7 是实际 FLAML，不是项目内 AutoML 风格。

| 延迟 | 折 | E2 最佳特征 | 基础 | 人工 | 自动排序 | Agent | 工艺 |
|---:|---|---|---:|---:|---:|---:|---:|
| 0 | fold1 | `feature_manual_ridge10` | 0.1642 | 0.1645 | 0.1626 | 0.1651 | 0.1686 |
| 0 | fold2 | `feature_agent_union_ridge10` | 0.0993 | 0.0993 | 0.0986 | 0.0999 | 0.1015 |
| 120 | fold1 | `feature_manual_ridge10` | 0.2116 | 0.2090 | 0.2098 | 0.2129 | 0.2197 |
| 120 | fold2 | `feature_manual_ridge10` | 0.1152 | 0.1149 | 0.1132 | 0.1170 | 0.1205 |

特征稳定性：0 分钟 top20 Jaccard 0.6667; 120 分钟 top20 Jaccard 0.6667。

负结果：A0 在 0/4 个真实折优于固定 PLS，在 1/4 个折优于 FLAML，在 2/4 个折优于固定规则。A0 的研发门控在 fold1 为 `shadow_only`，fold2 为 `keep_baseline`；不构成工业增益证据。
E2 自动排序是项目内训练相关性排序；A7 外部 FLAML 在 E3/E8 使用该自动特征集做模型搜索，不声称 FLAML 独立完成特征发现。

研发成本：112 次候选拟合（每折 16 类），候选拟合合计 227.98 秒；FLAML 共记录 99 个配置（计数来自 `config_history`，不等于所有内部尝试）。

![真实嵌套 E8](figures/real_e8.png)

## 5. E1 已知真值诊断对照

| 方法 | 主因准确率 | 原因召回 | 误报率 | 样本数 |
|---|---:|---:|---:|---:|
| `agent_hybrid` | 1.0000 | 1.0000 | 0.0000 | 24 |
| `fixed_rules` | 0.5417 | 0.4762 | 0.0000 | 24 |
| `statistical` | 0.6250 | 0.5714 | 0.0000 | 24 |

固定规则基线只看质量/契约阈值，统计基线只看相关性/分块变化；混合 Agent 同时使用两类证据。已知真值只用于评价，不传给诊断器。

| 已知场景 | 干预前 RMSE | 干预后 RMSE | 说明 |
|---|---:|---:|---|
| `clean` | 0.0780 | 0.0780 | 未干预/未提供恢复算子 (0/3) |
| `lag_hidden` | 0.7481 | 0.0780 | 针对性干预 (3/3) |
| `missing_sensor` | 0.4630 | 0.4116 | 针对性干预 (3/3) |
| `sensor_noise` | 0.5056 | 0.4569 | 针对性干预 (3/3) |
| `label_noise` | 0.8832 | 0.8832 | 未干预/未提供恢复算子 (0/3) |
| `time_misalignment` | 0.0782 | 0.0782 | 未干预/未提供恢复算子 (0/3) |
| `latent_unobserved` | 2.8385 | 2.8385 | 未干预/未提供恢复算子 (0/3) |
| `regime_change` | 1.6048 | 1.6048 | 未干预/未提供恢复算子 (0/3) |

## 6. E4 工艺知识与约束

| 方法 | 测试 RMSE 均值 | 约束违反率 | 说明 |
|---|---:|---:|---|
| `raw_current` | 0.9070 | — | 仿真对照 |
| `data_lag` | 0.1467 | — | 仿真对照 |
| `process_feature` | 0.1460 | — | 仿真对照 |
| `constrained` | 0.1460 | 0.0000 | 仿真对照 |
| `graybox_oracle` | 0.0778 | — | 已知方程 oracle |

约束模型使用非负滞后系数；灰箱使用已知工况方程，仅作仿真上界。不同工况 RMSE 已写入 JSON。

## 7. E5 多阶段与突变

| 场景 | 全局 | S3 在线残差 | 漂移检测后重训 | 固定多模型 oracle | 事件 F1 | 检测延迟 | 恢复时间 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `steady` | 0.0782 | 0.0801 | 0.0782 | 0.0782 | — | — | — |
| `load_change` | 0.4861 | 0.1364 | 0.2471 | 0.0782 | 0.9907 | 10.0000 | — |
| `phase_switch` | 0.3665 | 0.2845 | 0.1809 | 0.0782 | 0.5670 | 79.3333 | — |
| `slow_drift` | 0.5828 | 0.1450 | 0.2761 | 0.0782 | 0.9229 | 77.3333 | — |
| `abrupt_disturbance` | 0.5919 | 0.1902 | 0.6530 | 0.0782 | 0.9656 | 6.3333 | 20.0000 |
| `recovery` | 0.6239 | 0.1756 | 0.7380 | 0.0782 | 0.8697 | 6.3333 | 86.3333 |

| 路由方法 | 测试 RMSE 均值 | 说明 |
|---|---:|---|
| `global` | 0.4038 | 全局基线 |
| `fixed_multimodel_oracle` | 0.0802 | 已知工况 oracle |
| `dynamic_router` | 0.0805 | 可观测合成工况信号 |

路由对照：全局、固定多模型 oracle、可观测合成工况信号下的动态路由。固定多模型使用已知工况，不能当作现场可用模型。漂移后重训在突发扰动/恢复中不一定优于 S3 或静态，已保留负结果。

![E5 事件对照](figures/e5_events.png)

## 8. E6 能力迁移

| 场景 | 预算 | T1 直传 | T2 微调 | T3 对齐 | T4 CORAL | T0 重训 | 能力规划 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `target_shift` | 0 | 0.3574 | — | 0.3038 | 0.3071 | — | 0.3574 |
| `target_shift` | 20 | 0.3574 | 0.0847 | 0.3038 | 0.3071 | 0.1316 | 0.3574 |
| `target_shift` | 100 | 0.3574 | 0.0821 | 0.3038 | 0.3071 | 0.0818 | 0.0821 |
| `target_shift` | 200 | 0.3574 | 0.0809 | 0.3038 | 0.3071 | 0.0808 | 0.0809 |
| `covariate_shift` | 0 | 0.3866 | — | 0.1741 | 0.1768 | — | 0.3866 |
| `covariate_shift` | 20 | 0.3866 | 0.0847 | 0.1741 | 0.1768 | 0.1316 | 0.3866 |
| `covariate_shift` | 100 | 0.3866 | 0.0821 | 0.1741 | 0.1768 | 0.0818 | 0.0821 |
| `covariate_shift` | 200 | 0.3866 | 0.0809 | 0.1741 | 0.1768 | 0.0808 | 0.0809 |
| `regime_change` | 0 | 0.2053 | — | 0.2805 | 0.2845 | — | 0.2053 |
| `regime_change` | 20 | 0.2053 | 0.1248 | 0.2805 | 0.2845 | 0.1426 | 0.2053 |
| `regime_change` | 100 | 0.2053 | 0.0830 | 0.2805 | 0.2845 | 0.0790 | 0.0790 |
| `regime_change` | 200 | 0.2053 | 0.0793 | 0.2805 | 0.2845 | 0.0778 | 0.0778 |

能力规划使用目标标签预算内的时序内层验证选择；证据不足时保持 T1。负迁移、恢复率、适配时间和标签需求均记录在 JSON/CSV。

| 合成输入变化 | T1/中位数 | M2 KNN | 因果重构 |
|---|---:|---:|---:|
| `input_reduction` | 0.2250 | 0.2179 | 0.0825 |
| `input_addition` | 0.0825 | — | — |

策略选择质量（事后评价，不参与选择）：14/36 次与可用策略的 holdout 最优 ID 一致，平均 regret RMSE 0.0809。

### 真实同设备受控缺失与重构

| 延迟 | 折 | T1 直传/中位数 | M2 KNN | 能力规划 | 重构前 | 重构后 |
|---:|---|---:|---:|---:|---:|---:|
| 0 | fold1 | 0.2744 | 0.2741 | 0.2744 | 0.2742 | 0.2741 |
| 0 | fold2 | 0.0925 | 0.0926 | 0.0925 | 0.0926 | 0.0926 |
| 120 | fold1 | 0.2856 | 0.2855 | 0.2856 | 0.2857 | 0.2856 |
| 120 | fold2 | 0.1003 | 0.1002 | 0.1003 | 0.1002 | 0.1002 |

输入增加时额外变量被忽略；人工资产的 `diff6h__Th` 可由 `latest__Th - lag6h__Th` 因果重构。A0 资产另测 `pressure_balance_residual` 的依赖重构；折2 回退至固定 Persistence 时无对应可重构特征。KNN 参考集只用训练数据；能力规划用内层验证选择，未用 holdout 调参。

| 延迟 | 折 | A0 E3 资产 | A6 无规划/中位数 | A6 有规划 | 重构特征 | 重构前 | 重构后 |
|---:|---|---|---:|---:|---|---:|---:|
| 0 | fold1 | `model_agent_union_hist_gradient` | 0.2674 | 0.2674 | `pressure_balance_residual` | 0.2657 | 0.2657 |
| 0 | fold2 | `fixed_persistence` | 0.1112 | 0.1112 | `—` | 0.1112 | 0.1112 |
| 120 | fold1 | `model_agent_union_hist_gradient` | 0.2745 | 0.2745 | `pressure_balance_residual` | 0.2738 | 0.2738 |
| 120 | fold2 | `fixed_persistence` | 0.1328 | 0.1328 | `—` | 0.1328 | 0.1328 |

## 9. E7 长期运行与安全演进

| 标签延迟（行） | 静态 | S3 在线残差 | 无门控错误更新 | 影子 | 门控 | 回退成功 | 门控错误输出占比 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0.6065 | 0.1924 | 1.1508 | 0.6065 | 0.6098 | 3/3 | 0.0017 |
| 3 | 0.6065 | 0.2083 | 1.1508 | 0.6065 | 0.6161 | 3/3 | 0.0050 |
| 6 | 0.6065 | 0.2303 | 1.1508 | 0.6065 | 0.6258 | 3/3 | 0.0100 |

| 标签延迟（行） | 静态区间覆盖 | S3 区间覆盖 | 无门控区间覆盖 | 影子区间覆盖 | 门控区间覆盖 |
|---:|---:|---:|---:|---:|---:|
| 0 | 0.6650 | 0.6983 | 0.3072 | 0.6650 | 0.6650 |
| 3 | 0.6650 | 0.6900 | 0.3072 | 0.6650 | 0.6650 |
| 6 | 0.6650 | 0.6856 | 0.3072 | 0.6650 | 0.6650 |

区间名义覆盖 95%；半宽为预评估训练残差绝对值的 95% 分位数（合成），真实用内层验证残差。`wrong_update_rate` 表示首次错误提案是否上线（本受控实验为 1/1）；`wrong_live_fraction` 是实际错误输出占比，门控可在少量行后回退。零延迟为最小可用延迟 1 行：`max(delay,1)`，不假装同一行发布。

![E7 安全对照](figures/e7_safety.png)

| 真实延迟 | 折 | 静态 | S3 在线残差 | 无门控错误更新 | 影子 | 门控 | 回退成功 | 门控区间覆盖 | 门控错误输出占比 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | fold1 | 0.1640 | 0.1439 | 0.6070 | 0.1640 | 0.1649 | True | 0.8410 | 0.0006 |
| 0 | fold2 | 0.1001 | 0.0888 | 0.6044 | 0.1001 | 0.1015 | True | 0.9862 | 0.0004 |
| 120 | fold1 | 0.2152 | 0.1871 | 0.6265 | 0.2152 | 0.2166 | True | 0.8146 | 0.0011 |
| 120 | fold2 | 0.1117 | 0.0930 | 0.6156 | 0.1117 | 0.1143 | True | 0.9927 | 0.0009 |

真实 E7 只在同设备嵌套 holdout 上注入受控错误更新；不是现场故障。标签按 `target_time + release_lag <= origin` 因果发布；S3 为历史在线残差基线。

## 10. 合成 E8 消融与外部 AutoML

| 变体 | 测试 RMSE 均值 | 说明 |
|---|---:|---|
| `A0_full_agent` | 0.0780 | 受控消融 |
| `A1_no_diagnosis` | 0.7481 | 受控消融 |
| `A2_no_feature_discovery` | 0.7481 | 受控消融 |
| `A3_no_model_search` | 0.0780 | 受控消融 |
| `A4_no_process_knowledge` | 0.0782 | 受控消融 |
| `A4_full_process_knowledge` | 0.0780 | 受控消融 |
| `A6_no_transfer_planning` | 0.3591 | 受控消融 |
| `A6_full_transfer_planning` | 0.0762 | 受控消融 |
| `A7_external_automl` | 0.1311 | 外部 FLAML，预算 4 秒/种子 |
| `A8_fixed_rules` | 0.0780 | 受控消融 |
| `A9_no_agent` | 0.7481 | 受控消融 |

A5 无验证器为沙箱反例：注入越界候选，完整门控拒绝；绕过门控会产生不安全动作。固定规则可与 Agent 并列，不能归因于 LLM。

## 11. 结论与边界

- 已执行新方案内可在当前数据与环境下落地的对照/消融；真实跨设备/异构输入、跨工艺、未见真实工况、现场故障、生产审批及长期运行仍未验证，不能伪造。
- Agentic 体系的核心是职责分工、假设驱动工具调用、能力资产、独立验证与失败保持；不是只比较一个模型。
- 任何 Agent 收益都必须同时与固定强基线、人工、外部 AutoML 和固定规则对照；本报告保留负结果与并列。
- 外部 FLAML 有明确时间预算，结果不是 AutoML 的性能上界；字面 LLM 未运行，不归因于 LLM。真实 A0 未稳定优于固定 PLS/FLAML/规则；合成固定规则可并列，门控主要贡献是安全回退而非普遍精度提升。

## 12. 复现与产物

```bash
pip install -e '.[automl,orchestration,visualization]'
python run.py discovery-matrix --suite all --backend auto
python -m pytest -q -o addopts=''
```

- `matrix_results.json` / `manifest.json`：完整结果、配置、源码/数据哈希、预算与协议。
- `real_e8.csv` / `real_e6.csv` / `real_e7.csv` / `real_candidates.csv`：真实嵌套对照与消融。
- `synthetic_summary.csv` / `synthetic_results.json`：E1/E4–E8 合成对照。
- `architecture.json` / `trace.jsonl` / `capability_assets.json`：角色轨迹、失败安全与模型工件哈希。
- `coverage.json`：方案覆盖状态与证据范围。
- `real_e6.csv`：人工资产与 A0 E3 资产分别记录；A6 消融采用同一 A0 资产。
- `real_e7.csv` / `synthetic_summary.csv`：区间覆盖、错误更新率、错误输出占比、可用率与回退。

历史 2.0 最终测试报告仍位于 `../UPGRADE_2_0_REPORT.md`，本轮不覆盖。
