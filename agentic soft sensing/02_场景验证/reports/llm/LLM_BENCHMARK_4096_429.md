# 字面 LLM 算子选择对照

- 运行 ID：`2026-12-15T02:59:46.022116+00:00`
- 服务：`https://discovery-api.intern-ai.org.cn/v1`；模型：`deepseek-v4.1-flash-1017`；提供方协议：OpenAI-compatible。
- 连通性探针：connected；期望响应：True；时延：1.020 秒。
- 范围：8 个合成算子任务；只发送任务描述、结构化状态及本地可执行工具集的通用算子契约，不发送工业数据行、标签或报告。
- 候选范围：op.standard_scaling, op.median_imputation, op.knn_imputation, op.dynamic_feature_subset, op.validation_residual_interval, op.zscore_anomaly, op.stuck_sensor_detection, op.residual_monitor, op.drift_detection, op.output_validation。不提供期望算子；只选择主算子，依赖及要求的输出验证由本地展开。
- 对照：A0 确定性能力规划、A8 固定规则、A9 仅规划、A8_literal_llm 字面模型；专业工具在本地执行，LLM 不直接计算数值或批准部署。
- 任务 8；完成 7；错误 1；无效选择 0；计划正确 7；工具执行成功率 87.50%。
- 计划正确率 87.50%；平均规划时延 2.784 秒（含失败请求）；报告 token 总数 8165（服务报告用量的任务数 7）。

## 与原有基线对照

| 变体 | 计划正确 | 工具执行成功 | 依赖完整 | 平均规划 s | 平均工具执行 s |
|---|---:|---:|---:|---:|---:|
| A0_full | 100.00% | 100.00% | 100.00% | 0.000 | 0.001 |
| A8_rules | 100.00% | 100.00% | 100.00% | 0.000 | 0.001 |
| A9_planning_only | 100.00% | 0.00% | 100.00% | 0.000 | 0.000 |
| A8_literal_llm | 87.50% | 87.50% | 87.50% | 2.784 | 0.001 |

A9 设计上不执行工具；其 0% 执行成功不表示故障。LLM 的规划时延包含网络往返；确定性规划时延不涉及网络。

## 逐任务结果

| 任务 | LLM 选择 | 期望算子 | 计划正确 | 执行成功 | 状态 | 规划 s |
|---|---|---|---|---|---|---:|
| random_missing | op.knn_imputation | op.standard_scaling, op.knn_imputation | 是 | 是 | completed | 4.470 |
| structural_missing | — | op.dynamic_feature_subset | 否 | 否 | error | 1.095 |
| uncertainty | op.validation_residual_interval | op.validation_residual_interval | 是 | 是 | completed | 1.463 |
| drift | op.drift_detection | op.zscore_anomaly, op.residual_monitor, op.drift_detection | 是 | 是 | completed | 1.785 |
| sensor_bias | op.zscore_anomaly | op.zscore_anomaly | 是 | 是 | completed | 3.086 |
| sensor_stuck | op.stuck_sensor_detection | op.stuck_sensor_detection | 是 | 是 | completed | 1.197 |
| target_shift | op.residual_monitor | op.residual_monitor | 是 | 是 | completed | 1.939 |
| composed_missing_pipeline | op.knn_imputation | op.standard_scaling, op.knn_imputation, op.output_validation | 是 | 是 | completed | 7.240 |

## 错误明细

- `structural_missing`：`http_429`；finish_reason=`None`；reasoning_content=None；用量=None。

## 证据边界

- 这只是算子选择/依赖/本地工具执行的合成基准，不是迁移、缺失适配、诊断或生命周期的 LLM 收益证据。
- `A8_rules` 是固定规则基线；`A8_literal_llm` 是独立的字面模型对照，不应与 A0 的确定性规划混称。
- 模型输出只允许选择已注册且当前基准可执行的算子；未知选择不执行。服务错误、无效选择、成本与时延均保留，不能用成功任务替代全部任务。
- API 密钥仅用于鉴权，不进入提示词、配置、报告、trace 或 manifest；本地 credential 文件应仅当前用户可读。
