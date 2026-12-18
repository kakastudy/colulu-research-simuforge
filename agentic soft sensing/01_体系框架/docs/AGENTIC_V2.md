# Agentic Soft Sensing v2：框架、执行反馈与反向优化

## 1. 目标与边界

v2 按原稿重建“结构化规划 → 本地证据 → 专业工具 → 独立准入 → 版本/监控/回退 → 反馈”闭环。原稿允许统一编排器加职责模块，不要求每个职责都由独立 LLM 实现。LLM 是可选策略提议器；它不计算预测、不批准部署、不接收工业观测。

- 合成闭环：两类领域、10 场景、开发种子 42/43、holdout 44；A0–A9 与 A0_optimized。
- 真实聚焦：Mendeley 同一资产、3 个滚动折、2 种标签延迟假设、5 类缺失×4 比例（10/20/30/50%）、5 档目标标签预算；fold 0/1 选反馈策略，fold 2 只评估。新增真正的 MICE 基线，旧 `M3_label_history` 为 E6 别名。
- 真实回放：新 `AgenticWorkflow` 复用 E2–E5 `RealTools`，只在同一资产时间切分上运行。
- E1 与原 E6 离线参考复跑保存在独立目录；不覆盖历史报告，不把字面 LLM 算子基准改写为迁移/缺失/生命周期收益。

## 2. 模块与状态机

`src/agentic_soft_sensing/agentic/`：

- `contracts.py`：白名单 `TaskRequest`、结构化 `AgentPlan`、A0–A9 配置、`AgentState`。
- `planner.py`：强规则、字面 LLM、共识覆盖；JSON 契约与缓存；服务/输出错误回退规则。
- `workflow.py`：理解 → 诊断 → 适配 → 迁移 → 独立评估 → 生命周期；工具失败触发重规划但本地强制保留稳定模型。
- `policies.py`：迁移验证裕度/时间块稳定性、缺失 KNN 回退、状态证据门槛。
- `feedback.py`：合成开发集反馈与真实开发折反馈；holdout 不参与策略选择。
- `experiment.py`：合成 A0–A9 与 holdout 优化变体。
- `real_benchmark.py`：真实 T0–T4、M1–M3、A1–A4/A8、反馈网格与 7 天配对统计。
- `report.py`：中文汇总与证据边界。
- `performance.py` / `visualization.py` / `performance_report.py`：离线 E1–E6/v2 逐行性能、7 天块统计、原稿 Figure 1–7 与实测/预测补充图。

独立安全层不由规划器关闭：模型/单位/资产/工艺契约、独立 `AdmissionGate`、输出验证、版本与回退。A5/A7 仅作为受控消融，不能作为部署策略。

## 3. 真实反馈策略

- 迁移：直传 T1 是强基线。候选必须通过内部时间 holdout 的改善裕度、3 个时间块稳定性与最少目标标签数。网格由开发折 0/1 选择；fold 2 不参与选择。
- 缺失：KNN 为全局/桶/未知状态回退。只有状态验证样本足够且其他动作超过改善裕度才切换；不把“相对 Median 更好”解释为相对 KNN 收益。
- 真实回放使用 `AgenticWorkflow(A0_full)`；配置中的保守阈值来自开发反馈，但没有传入 `optimized_policy` 对象，不能说开发反馈策略已回放。受控可恢复偏移可通过强验证证据选择 T2；自然漂移/不足证据时保持稳定模型。

## 4. 隐私与可复现

默认不联网。`agentic-ablation`、`agentic-real`、`agentic-replay` 默认离线；只有显式 `--llm` 才创建客户端。真实请求只含通用模板与 `observations=not_shared`；合成请求只含 `drift/missing/target_labels` 等白名单状态，不含隐藏故障、候选偏差、期望动作或工业数据。凭据不进入项目、报告、trace 或提示词。

```bash
python run.py agentic-ablation
python run.py agentic-real
python run.py agentic-replay
python run.py agentic-e1
python run.py phase6 --output reports/agentic_v2/e6_reference
python run.py agentic-report
python run.py agentic-evaluate
python -m pytest -q
```

报告与原始结果位于 `reports/agentic_v2/`。旧 `reports/phase1`–`phase6`、`p3`、`p3_real` 与 `reports/llm/` 保持独立。
