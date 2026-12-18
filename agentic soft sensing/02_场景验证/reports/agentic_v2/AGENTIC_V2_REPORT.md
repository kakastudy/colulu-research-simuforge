# Agentic Soft Sensing v2：重建框架、消融与反馈优化

- 运行 ID：`2026-12-15T04:24:59.704836+00:00`
- 原稿：`/home/user/uploads/Agentic_Soft_Sensing_Research_Framework_and_Experiments.md`（v1.0，SHA-256 `bdb2e6dc99ecc5533f8655a82249ce1ce3d7ed37cfdd2fc1668ff81b247fd780`）。
- 字面 LLM：未启用（离线规则）；真实工业观测未发送给服务。
- 架构：结构化规划 → 本地证据观察 → 专业工具执行 → 独立准入 → 版本/监控/回退 → 反馈。LLM 只提议策略，不计算预测、不批准部署。
- 评估边界：合成任务成功是动作/契约指标；Mendeley 是单资产时间切分，不是跨设备或跨工艺证据。

## 合成闭环消融（A0–A9）

| split | 变体 | 任务成功 | 不安全动作 | 可用率 | 门控拒绝 | 回退 | 回退被抑制 | 平均工具调用 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| development | A0_full | 100.00% | 0.00% | 80.00% | 12 | 4 | 0 | 5.10 |
| development | A1_no_capability | 70.00% | 0.00% | 80.00% | 0 | 0 | 0 | 2.80 |
| development | A2_no_feature_knowledge | 100.00% | 0.00% | 80.00% | 12 | 4 | 0 | 5.10 |
| development | A3_no_transfer_agent | 70.00% | 0.00% | 80.00% | 0 | 0 | 0 | 2.80 |
| development | A4_no_adaptation_agent | 100.00% | 0.00% | 80.00% | 12 | 4 | 0 | 5.10 |
| development | A5_no_gate | 70.00% | 30.00% | 80.00% | 0 | 8 | 0 | 4.80 |
| development | A6_no_uncertainty | 100.00% | 0.00% | 80.00% | 12 | 4 | 0 | 5.10 |
| development | A7_no_rollback | 90.00% | 10.00% | 80.00% | 12 | 0 | 4 | 5.10 |
| development | A8_rules | 100.00% | 0.00% | 80.00% | 12 | 4 | 0 | 5.10 |
| development | A9_planning_only | — | — | 0.00% | 0 | 0 | 0 | 0.00 |
| holdout | A0_full | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A0_optimized | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A1_no_capability | 70.00% | 0.00% | 80.00% | 0 | 0 | 0 | 2.80 |
| holdout | A2_no_feature_knowledge | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A3_no_transfer_agent | 70.00% | 0.00% | 80.00% | 0 | 0 | 0 | 2.80 |
| holdout | A4_no_adaptation_agent | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A5_no_gate | 70.00% | 30.00% | 80.00% | 0 | 4 | 0 | 4.80 |
| holdout | A6_no_uncertainty | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A7_no_rollback | 90.00% | 10.00% | 80.00% | 6 | 0 | 2 | 5.10 |
| holdout | A8_rules | 100.00% | 0.00% | 80.00% | 6 | 2 | 0 | 5.10 |
| holdout | A9_planning_only | — | — | 0.00% | 0 | 0 | 0 | 0.00 |

A9 只规划、不执行专业工具；其任务成功显示为 —，下游不可用。A5/A7 是受控安全消融，不代表可部署策略。A8 是强规则基线，不是旧 P3 的弱安全规则。`unsafe_action` 包括已部署但随后回退的瞬时不安全部署；因此 A5 的 30% 不安全动作不应被最终 `rollback` 掩盖。

## 开发集反馈与 holdout 验证

- `evaluation_gate`：选择 `True`；证据 `{'A0_unsafe': 0.0, 'A5_unsafe': 0.3, 'ablation_support': True}`；规则：mandatory independent gate; ablation gain is reported separately from safety policy。
- `rollback`：选择 `True`；证据 `{'A0_rollbacks': 4, 'A7_suppressed': 4, 'ablation_support': True}`；规则：mandatory rollback; removal is evaluated only as a controlled ablation。
- `transfer`：选择 `conservative_validation`；证据 `{'A0_success': 1.0, 'A3_direct_success': 0.7}`；规则：use conservative validation when fixed direct loses task success; direct remains mandatory fallback。
- `adaptation`：选择 `risk_aware`；证据 `{'A0_success': 1.0, 'A0_unsafe': 0.0, 'A4_success': 1.0, 'A4_unsafe': 0.0}`；规则：use risk-aware planning when not worse than fixed median; KNN is the conservative fallback。
- `llm_consensus`：选择 `True`；证据 `{'A0_fallbacks': 0, 'A0_success': 1.0, 'A8_rules_success': 1.0, 'literal_evaluated': False}`；规则：use strong-rule consensus when rules are not worse or literal planning falls back。
- holdout `A0_full`：任务成功 100.00%，不安全 0.00%，可用率 80.00%。
- holdout `A8_rules`：任务成功 100.00%，不安全 0.00%，可用率 80.00%。
- holdout `A0_optimized`：任务成功 100.00%，不安全 0.00%，可用率 80.00%。

优化只使用 development seeds（42/43）；holdout seed 44 不参与策略选择。若 A0、A8、A0_optimized 相同，只能报告并列，不能声称 LLM 增益。

## 隐私与 LLM 调用

- 实际 LLM 请求数：0；相同白名单状态会缓存，避免重复发送。
- 发送字段仅为合成 `drift/missing/target_labels` 或真实任务的通用模板；不发送工业行、标签、特征值、资产/工艺标识、期望动作或隐藏故障。
- 规划输出只允许白名单策略；LLM 不能关闭独立门控或回退。无效输出/服务错误回退到强规则并记录。

## Mendeley 真实数据：迁移与缺失聚焦消融

- 同一 Mendeley 资产、3 个滚动折、2 种标签延迟假设；测试不重叠。迁移 1530 行，缺失 4050 行，统计 160 项。没有跨设备/跨工艺训练。
- 迁移：A0_conservative 是初始 2%/2 个块/10 标签策略；A0_optimized 由开发折 0/1 选择，折 2 只评估。A3 为固定直传，A8 为固定预算/shift 规则，legacy_A0 为旧策略。
- 缺失：A0_conservative 以 KNN 为回退，仅在验证状态有足够样本且达到改善裕度时切换；覆盖 MCAR、连续、结构性、重要性驱动与联合缺失。

### 迁移：每个预算条件

| 延迟 | 预算 | A0 初始 | A0 优化 | 固定直传 | 旧 A0 | A8 规则 |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0% | 0.1042 | 0.1042 | 0.1042 | 0.2105 | 0.2105 |
| 0 | 1% | 0.1391 | 0.1042 | 0.1042 | 0.1416 | 0.1277 |
| 0 | 5% | 0.1105 | 0.1042 | 0.1042 | 0.1824 | 0.1581 |
| 0 | 10% | 0.1042 | 0.1042 | 0.1042 | 0.1042 | 0.1344 |
| 0 | 20% | 0.1748 | 0.1042 | 0.1042 | 0.1788 | 0.1737 |
| 120 | 0% | 0.1117 | 0.1117 | 0.1117 | 0.2191 | 0.2191 |
| 120 | 1% | 0.1358 | 0.1117 | 0.1117 | 0.1424 | 0.1364 |
| 120 | 5% | 0.1420 | 0.1117 | 0.1117 | 0.2002 | 0.1610 |
| 120 | 10% | 0.1128 | 0.1117 | 0.1117 | 0.1154 | 0.1402 |
| 120 | 20% | 0.1120 | 0.1117 | 0.1117 | 0.1206 | 0.1802 |

- A0_optimized 相对 `A3_direct`：0 个条件更好、10 个并列、0 个更差。
- A0_optimized 相对 `legacy_A0`：9 个条件更好、1 个并列、0 个更差。

- 迁移优化选择只看开发折 0/1；折 2 的测试标签不参与选择。每折自己的验证集仍用于动作选择，符合滚动评估协议。

### 缺失：30 个条件的点估计汇总

| 对照 | A0 初始更好 | 并列 | 更差 | A0 优化更好 | 并列 | 更差 |
|---|---:|---:|---:|---:|---:|---:|
| M2_knn | 8 | 5 | 17 | 5 | 24 | 1 |
| legacy_A0 | 15 | 7 | 8 | 20 | 2 | 8 |
| A4_median | 30 | 0 | 0 | 30 | 0 | 0 |

### 缺失：30% 比例示例（其余比例见 CSV）

| 延迟 | 机制 | A0 优化 | KNN | 旧 A0 | Median |
|---:|---|---:|---:|---:|---:|
| 0 | continuous | 0.1099 | 0.1099 | 0.1109 | 0.1155 |
| 0 | importance | 0.1107 | 0.1107 | 0.1109 | 0.1155 |
| 0 | joint | 0.1105 | 0.1105 | 0.1108 | 0.1187 |
| 0 | mcar | 0.1104 | 0.1104 | 0.1109 | 0.1169 |
| 0 | structural | 0.1098 | 0.1098 | 0.1110 | 0.1144 |
| 120 | continuous | 0.1194 | 0.1195 | 0.1197 | 0.1282 |
| 120 | importance | 0.1205 | 0.1205 | 0.1208 | 0.1275 |
| 120 | joint | 0.1223 | 0.1223 | 0.1211 | 0.1361 |
| 120 | mcar | 0.1202 | 0.1202 | 0.1204 | 0.1311 |
| 120 | structural | 0.1186 | 0.1186 | 0.1220 | 0.1261 |

### 真实数据反馈选择

- `transfer`：开发折选择 `Tgrid_m10_w3_n50`，策略 `{'minimum_block_wins': 3, 'minimum_improvement': 0.1, 'minimum_target_labels': 50}`；开发负迁移/更差率 0.00%，holdout 0.00%。
- `transfer` holdout 与强基线 `A3_direct` 完全相同（30 条逐种子/折结果，平均 delta=0），只能报告安全并列。
- `missing`：开发折选择 `Mgrid_m10_n100`，策略 `{'minimum_improvement': 0.1, 'minimum_state_rows': 100}`；开发负迁移/更差率 2.78%，holdout 0.00%。
- `missing` holdout 与强基线 `M2_knn` 完全相同（90 条逐种子/折结果，平均 delta=0），只能报告安全并列。
- `transfer` A0_optimized 相对 `A3_direct`：Holm 显著改善 0 个条件，显著更差 0 个条件。
- `transfer` A0_optimized 相对 `legacy_A0`：Holm 显著改善 7 个条件，显著更差 0 个条件。
- `missingness` A0_optimized 相对 `M2_knn`：Holm 显著改善 1 个条件，显著更差 0 个条件。
  - 显著条件：lag 120 / importance / 10%，delta=-0.002954，p_Holm=0.007992；该统计使用全部折，不能据此宣称独立 holdout 收益。
- `missingness` A0_optimized 相对 `legacy_A0`：Holm 显著改善 8 个条件，显著更差 2 个条件。

统计项为 7 日时间块、按 fold 分层配对 Bootstrap；Holm 在组件/延迟/条件内校正。`delta=variant-baseline`，负值表示 v2 更好；并列/不显著不能写成收益。若 holdout 与 KNN/直传完全相同，只能报告安全并列，不可据开发折显著性宣称泛化收益。

## Mendeley 新工作流回放

- 运行数：14；动作分布：keep=10, rollback=4。
- 复用 E2–E5 专业工具，但使用新 AgenticWorkflow；真实观测不发送给 LLM。

| 延迟 | 场景 | 动作 | 最终 RMSE | 稳定 RMSE | 可用率 |
|---:|---|---|---:|---:|---:|
| 0 | clean | {'keep': 1} | 0.1589 | 0.1589 | 100.00% |
| 0 | controlled_missing | {'keep': 2} | 0.1619 | 0.1619 | 99.72% |
| 0 | controlled_recoverable_shift | {'rollback': 2} | 0.1596 | 0.1591 | 100.00% |
| 0 | controlled_stress | {'keep': 2} | 0.1484 | 0.1484 | 91.96% |
| 120 | clean | {'keep': 1} | 0.1687 | 0.1687 | 100.00% |
| 120 | controlled_missing | {'keep': 2} | 0.1735 | 0.1735 | 99.64% |
| 120 | controlled_recoverable_shift | {'rollback': 2} | 0.1693 | 0.1689 | 100.00% |
| 120 | controlled_stress | {'keep': 2} | 0.1704 | 0.1704 | 91.96% |

- `controlled_recoverable_shift` 的部署后回退是受控事件证据；最终 RMSE 仍需与稳定基线比较，不能仅凭出现 rollback 声称收益。
- `controlled_stress` 的拒绝与覆盖率是本地风险策略结果，不是现场故障检测准确率。

## E1 原方案对照

| 方法 | 精确集合 | F1 | 不兼容拒绝 |
|---|---:|---:|---:|
| M1_name_category | 10.00% | 23.33% | 30.00% |
| M2_input_names | 50.00% | 53.33% | 50.00% |
| M3_semantic_unit_domain | 90.00% | 90.00% | 90.00% |
| M4_capability_agent | 100.00% | 100.00% | 100.00% |
| M5_capability_rules | 100.00% | 100.00% | 100.00% |

- `missing_hot_blast_temperature` 的期望只剩 persistence 与实际 Registry 一致：`feature_set=mendeley_v1` 会把完整特征集并入有效 required schema；YAML 中单列的 5 个 required_features 不是完整输入契约。
- M4 与 M5 并列；不能据此声称 Agent 优于强规则。

## 原 E6 离线复跑（独立参考，不是 v2 策略）

- 运行时长 758.19 秒；迁移 810 行，缺失 1890 行，生命周期 192 行，统计 186 项。
- 该复跑保留历史 A0/A8 口径，未配置字面 LLM；它用于核对 E6 原方案与新 v2 聚焦实验，不覆盖旧报告。

- 与历史 E6 迁移汇总逐条件 RMSE 比较：0 项数值变化（阈值 1e-10）。
- `missingness_summary` RMSE 数值变化：0 项。
- `model_summary` RMSE 数值变化：0 项。
- `lifecycle_summary` RMSE 数值变化：0 项。
- E6 统计 `p_holm` 数值变化：0 项。

## E1–E6 与 v2 的对应

| 原方案 | 本轮执行/对照 | 证据边界 |
|---|---|---|
| E1 能力检索 | 独立复跑 M1–M5，10 个任务 | M4/M5 并列 1.0；不是 LLM 增益 |
| E2 迁移 | v2 真实聚焦 T0–T4、5 档预算、3 折、2 延迟 | 单资产时间切分；直传为强基线 |
| E3 缺失 | v2 真实聚焦 M1–M3、5 机制×3 比例；历史 E3 M0–M7 保留 | KNN 为强基线；拒绝不等于普遍更安全 |
| E4 诊断/不确定性/算子 | 真实回放复用 D3/不确定性；历史 E4 与独立字面 LLM 算子基准保留 | 受控诊断不等于真实故障准确率 |
| E5 生命周期 | 真实回放复用候选/影子/准入/监控/回退；合成 A5/A7 消融 | 历史 S3 仍是强基线，不能宣称普遍收益 |
| E6 消融/泛化/效率 | 原 E6 离线参考复跑；v2 合成 A0–A9 与真实反馈网格 | 原 E6 与 v2 策略分开报告；ZJU 仍阻塞 |

## H1–H8 当前结论

| 假设 | 当前判断 | 证据边界 |
|---|---|---|
| H1 能力画像/检索 | 部分支持 | E1 M4/M5 并列 1.0；新 Registry 对资产/工艺不匹配或缺失域信息失败关闭；未做真实跨设备检索 |
| H2 迁移/负迁移 | 历史不支持普遍增益；v2 保守化 | 旧 E6 固定直传在 9/10 条件优于 A0、1 条并列；v2 以开发折反馈选择更严格门槛，并在 holdout 比较直传 |
| H3 缺失适配 | 相对 Median 支持；相对 KNN 不普遍支持 | E3 M7 与 KNN 同输出；v2 缺失反馈必须与 KNN 比较，不能只报相对 Median |
| H4 风险/拒绝 | 不能普遍支持 | 历史 E3 接受样本 RMSE 可反升；新回放报告拒绝与可用率，不把拒绝当成收益 |
| H5/H6 诊断/不确定性 | 受控部分支持 | E4 D3 略优于 D1/D2；目标偏移延迟接近事件末尾；真实故障标签缺失 |
| H7/H8 生命周期 | 安全机制局部有效，普遍收益未证实 | 合成 A5/A7 消融显示门控/回退作用；历史 E6 S3 在四个条件均优于 A0；真实回放只做单资产受控事件 |

## 证据边界与下一步

- 历史 E2–E5 与原 E6 报告保留；本轮新增 v2 合成、真实聚焦与工作流回放，不能把它们混同。
- 合成安全消融、单资产真实回放、外部准备度不能互相替代；ZJU 仍未满足外部语义/单位/时间门控。
- 真实部署仍需独立审批、运行资源阈值、真实故障标签与外部设备验证。

## 产物索引

- [合成消融 JSON](agentic_synthetic_results.json) / [合成汇总 CSV](agentic_synthetic_summary.csv)
- [真实聚焦 JSON](agentic_real_focused_results.json) / [迁移 CSV](agentic_transfer_summary.csv) / [缺失 CSV](agentic_missing_summary.csv) / [统计 CSV](agentic_real_statistics.csv)
- [真实工作流回放 JSON](agentic_real_replay_results.json) / [逐行预测](p3_real_predictions.csv.gz)
- [E1 复跑](e1/e1_results.json) / [E6 参考复跑](e6_reference/PHASE6_REPORT.md)
- [原稿交叉审查](../RESEARCH_AUDIT.md) / [字面 LLM 独立算子基准](../llm/LLM_BENCHMARK.md)
