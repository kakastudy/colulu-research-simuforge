# P3 真实数据系统接入报告（Mendeley 单设备）

- 证据类型：`single_device_time_split_controlled`；资产：`evraz_zsmk_blast_furnace`；工艺：`blast_furnace`。
- 共同目标行：16585；运行：14；跨设备运行：`False`；跨工艺运行：`False`。
- 标签延迟 0/120 分钟是显式假设，不是现场观测。受控缺失/漂移/回退是对真实时间序列的人工干预，不是观察到的工业故障。

## 统一入口与真实算法

`SystemWorkflow` 的六职责保持不变；`RealTools` 实现同一 `ToolProvider`，不复制一套并行算法。

- **E2**：`transfer.strategies.make_context`, `transfer.strategies.agent_selection`, `transfer.strategies.fit_scratch`, `transfer.strategies.fit_fine_tune`, `transfer.strategies.predict_strategy`。
- **E3**：`adaptation.strategies.training_importance`, `adaptation.strategies.GroupImputers`, `adaptation.strategies.SubsetBank`, `adaptation.planner.calibrate_policy`, `adaptation.planner.adaptive_actions`, `adaptation.planner.risk_scores`。
- **E4**：`intelligence.diagnosis.causal_residual_signal`, `intelligence.diagnosis.fit_diagnosis_stats`, `intelligence.diagnosis.input_signals`, `intelligence.diagnosis.diagnose`, `intelligence.uncertainty.calibrate_uncertainty`。
- **E5**：`lifecycle.strategies.fit_candidate`, `lifecycle.strategies.shadow_metrics`, `lifecycle.strategies.input_quality`, `lifecycle.strategies.release_ends`, `lifecycle.strategies.safe_array`, `lifecycle.admission.AdmissionGate`, `lifecycle.manager.LifecycleManager`。

## 时间协议

| 标签延迟 | train | validation | shadow | test |
|---|---:|---:|---:|---:|
| 0 | 9951 | 2487 | 1659 | 2488 |
| 120 | 9951 | 2487 | 1659 | 2488 |

- 训练：仅 train 拟合稳定模型、E3 训练参考、E4 统计与集成。
- 验证：仅 clean validation 做 E3 策略/风险与 E4 不确定性校准；E2/E5 候选仅用发布时间不晚于首个 shadow forecast origin 的 validation 标签。
- 影子：仅使用发布时间不晚于首个 test forecast origin 的 shadow 标签；E3 风险拒绝行不进入候选准入指标。
- 测试：只用于因果 chunk 监控（每个 chunk origin 已发布的历史标签）与最终离线评估；不参与拟合、策略选择或门控阈值。

## 场景汇总

| 延迟 | 场景 | 运行 | 动作 | 门控拒绝 | 回退 | 稳定 RMSE | 最终 RMSE | 预测可用率 | 区间覆盖 | 不安全率 |
|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | `clean` | 1 | {'keep': 1} | 1 | 0 | 0.158940 | 0.158940 | 1.000000 | 0.816720 | 0.049839 |
| 0 | `controlled_missing` | 2 | {'keep': 2} | 2 | 0 | 0.161503 | 0.161503 | 0.997186 | 0.810764 | 0.048972 |
| 0 | `controlled_recoverable_shift` | 2 | {'rollback': 2} | 0 | 2 | 0.159078 | 0.159614 | 1.000000 | 0.814711 | 0.049839 |
| 0 | `controlled_stress` | 2 | {'keep': 2} | 2 | 0 | 0.148414 | 0.148414 | 0.919614 | 0.734921 | 0.072334 |
| 120 | `clean` | 1 | {'keep': 1} | 1 | 0 | 0.168740 | 0.168740 | 1.000000 | 0.829582 | 0.067524 |
| 120 | `controlled_missing` | 2 | {'keep': 2} | 2 | 0 | 0.171234 | 0.171234 | 0.996383 | 0.823518 | 0.065147 |
| 120 | `controlled_recoverable_shift` | 2 | {'rollback': 2} | 0 | 2 | 0.168867 | 0.169311 | 1.000000 | 0.830386 | 0.069534 |
| 120 | `controlled_stress` | 2 | {'keep': 2} | 2 | 0 | 0.170385 | 0.170385 | 0.919614 | 0.718969 | 0.109047 |

## 关键职责证据

| 延迟 | 场景 | seed | E4 漂移 | E3 动作 | E2 选择 | 候选 | 门控 | 动作 | 版本 |
|---:|---|---:|---|---|---|---|---|---|---|
| 0 | `clean` | 42 | True | none | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 0 | `controlled_missing` | 42 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 0 | `controlled_missing` | 43 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 0 | `controlled_stress` | 42 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement,risk_increase,interval_coverage_below_minimum | keep | v0_base |
| 0 | `controlled_stress` | 43 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement,risk_increase,interval_coverage_below_minimum | keep | v0_base |
| 0 | `controlled_recoverable_shift` | 42 | True | none | T2_fine_tune | T2_fine_tune | — | rollback | v0_base |
| 0 | `controlled_recoverable_shift` | 43 | True | none | T2_fine_tune | T2_fine_tune | — | rollback | v0_base |
| 120 | `clean` | 42 | True | none | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 120 | `controlled_missing` | 42 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 120 | `controlled_missing` | 43 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement | keep | v0_base |
| 120 | `controlled_stress` | 42 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement,risk_increase,interval_coverage_below_minimum | keep | v0_base |
| 120 | `controlled_stress` | 43 | True | e3_adaptive_planner | T1_direct | E5_refit | insufficient_improvement,risk_increase,interval_coverage_below_minimum | keep | v0_base |
| 120 | `controlled_recoverable_shift` | 42 | True | none | T2_fine_tune | T2_fine_tune | — | rollback | v0_base |
| 120 | `controlled_recoverable_shift` | 43 | True | none | T2_fine_tune | T2_fine_tune | — | rollback | v0_base |

## 关键发现与失败边界

- 无注入 clean 上 D3 仍报告 covariate_shift：[672, 672] 行（各延迟 validation 共 2487 行）。没有真实故障标签，不能把这些告警解释为已验证误报率或真实故障。
- E2 选择 T1 直传时，统一入口另提 E5 生命周期 refit 供独立影子门控评估；本次实际拟合 10 次。它不是 E5 优于 E2 的声明。
- 受控可恢复偏移（延迟 0）：影子稳定/候选 RMSE 0.124531/0.105923；动作 `rollback`；回退 chunk `5`；候选活跃期逐行输出回退 `0` 行（全测试反事实越界 `20` 行）。
- 受控可恢复偏移（延迟 120）：影子稳定/候选 RMSE 0.159223/0.112566；动作 `rollback`；回退 chunk `2`；候选活跃期逐行输出回退 `0` 行（全测试反事实越界 `23` 行）。
- 受控目标偏移并未被 D3 标为 `target_shift`；触发仍来自 covariate 告警与自然信号，不能声称目标漂移诊断正确。E2 T2、独立准入与 E5 回退是可验证的系统路径。
- 受控 stress 的 E3 行级风险拒绝：[200] 行/2488；拒绝行不输出数值，预测可用率与全样本误差分开报告。

## 证据与边界

- 单位契约：已知必需特征单位严格检查；显式未知单位：`latest__R, mean6h__R`。未知不等于已验证；不用于外部映射。
- `p3_real_results.json`：完整职责、门控、版本、E3 策略/风险、E4 阈值、E2/E5 选择与外部准备度。
- `p3_real_detail.csv`：逐运行摘要；`p3_real_summary.csv`：场景汇总。
- `p3_real_predictions.csv.gz`：逐行目标/预测、版本、E3 动作/风险/接受、受控真值标记。
- `trace.jsonl`：逐场景真实算子调用（含成功/耗时）；`run_manifest.json`、`test_results.txt`、`run.log`：可追溯运行证据。
- 外部准备度：`blocked`；阻塞项：`target_units, feature_mapping, sensor_timestamp_semantics, label_release_protocol, timezone, horizon_alignment`。ZJU 未训练、未合并。
- 这不是跨设备/跨工艺验证，不是字面 LLM 收益，也不把受控事件当作真实故障标签。
