# 字面 LLM 验证运行记录

本记录只涉及新增的独立合成算子对照；历史 E4/E6 原始报告与结论没有重写，也没有重跑完整实验。所有请求只发送合成任务描述、结构化状态和通用算子契约；不发送工业数据、标签或报告。API 密钥仅用于鉴权，不进入提示词、报告或 manifest。

| 轮次 | 配置/范围 | 结果 | 证据 |
|---|---|---|---|
| 初始调试 | 256 token；全 Registry 候选；未提供额外阈值提示 | 6/8 完成、5/8 计划正确；`sensor_bias`、`composed_missing_pipeline` 空响应；`random_missing` 选了 `op.mice_imputation`（本地 E6 算子 harness 未实现该工具） | [JSON](operator_benchmark_initial_256.json) / [报告](LLM_BENCHMARK_INITIAL_256.md) |
| 调试二 | 1024 token；限制到 10 个本地可执行算子；临时提供原确定性规则的 MCAR 20% 阈值提示 | 7/8 完成且计划正确；`composed_missing_pipeline` 返回 `finish_reason=length`、`has_reasoning_content=true`，空最终内容 | [JSON](operator_benchmark_1024.json) / [报告](LLM_BENCHMARK_1024.md) |
| 调试三 | 4096 token；10 个可执行候选；移除阈值提示；澄清只选主算子、依赖本地展开 | 7/8 完成且计划正确；`structural_missing` 返回 HTTP 429；其他 7 个均正确 | [JSON](operator_benchmark_4096_429.json) / [报告](LLM_BENCHMARK_4096_429.md) |
| 最终独立运行 | 4096 token、90 秒；10 个可执行候选；无期望算子或阈值提示；对 429/5xx 最多重试 2 次 | 探针返回 `OK`；8/8 完成、8/8 计划正确、8/8 本地执行成功；无错误/无效选择；8 次请求，未触发重试 | [JSON](operator_benchmark.json) / [报告](LLM_BENCHMARK.md) / [探针](probe.json) |

最终运行的 A0 与 A8 固定规则同为 8/8 计划正确及本地执行成功；A9 计划 8/8、执行 0/8（设计如此）。因此没有相对规则增益证据。LLM 平均规划约 2.037 秒（含网络），A0/A8 为本地微秒级。最终 8 个任务中，`random_missing` 未提供阈值提示，模型仍选择 `op.knn_imputation`；`composed_missing_pipeline` 选择 KNN，依赖与要求的输出验证由本地展开。

最终运行 ID：`2026-12-15T03:03:21.315411+00:00`。服务返回 token 用量：8 个任务共 9,578；独立探针另计 56。服务用量不等同于账单或价格。
