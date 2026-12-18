# 字面 LLM 算子选择对照

- 运行 ID：`2026-12-15T02:48:02.451573+00:00`
- 服务：`https://discovery-api.intern-ai.org.cn/v1`；模型：`deepseek-v4.1-flash-1017`；提供方协议：OpenAI-compatible。
- 范围：8 个合成算子任务；只发送任务描述、结构化状态和通用算子契约，不发送工业数据行、标签、密钥或报告。
- 对照：A0 确定性能力规划、A8 固定规则、A9 仅规划、A8_literal_llm 字面模型；专业工具在本地执行，LLM 不直接计算数值或批准部署。
- 任务 8；完成 6；错误 2；无效选择 0；计划正确 5；执行成功率 62.50%。
- 计划正确率 62.50%；平均规划时延 2.174 秒；报告 token 总数 13793（仅服务返回时可用）。

## 逐任务结果

| 任务 | LLM 选择 | 期望算子 | 计划正确 | 执行成功 | 状态 | 规划 s |
|---|---|---|---|---|---|---:|
| random_missing | op.mice_imputation | op.standard_scaling, op.knn_imputation | 否 | 否 | completed | 2.578 |
| structural_missing | op.dynamic_feature_subset | op.dynamic_feature_subset | 是 | 是 | completed | 1.600 |
| uncertainty | op.validation_residual_interval | op.validation_residual_interval | 是 | 是 | completed | 1.600 |
| drift | op.drift_detection | op.zscore_anomaly, op.residual_monitor, op.drift_detection | 是 | 是 | completed | 3.713 |
| sensor_bias | — | op.zscore_anomaly | 否 | 否 | error | 2.356 |
| sensor_stuck | op.stuck_sensor_detection | op.stuck_sensor_detection | 是 | 是 | completed | 1.243 |
| target_shift | op.residual_monitor | op.residual_monitor | 是 | 是 | completed | 1.417 |
| composed_missing_pipeline | — | op.standard_scaling, op.knn_imputation, op.output_validation | 否 | 否 | error | 2.886 |

## 证据边界

- 这只是算子选择/依赖/本地工具执行的合成基准，不是迁移、缺失适配、诊断或生命周期的 LLM 收益证据。
- `A8_rules` 是固定规则基线；`A8_literal_llm` 是独立的字面模型对照，不应与 A0 的确定性规划混称。
- 模型输出只允许选择已注册算子；未知选择不执行。服务错误、无效选择、成本与时延均保留，不能用成功任务替代全部任务。
- API 密钥不写入配置、报告、trace 或 manifest；本地 credential 文件应仅当前用户可读。
