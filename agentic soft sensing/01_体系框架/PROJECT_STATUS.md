# 项目状态（持续回溯）

## 初始目标（不变）

搭建一整套通用、可扩展、可验证的 Agentic Soft Sensing 体系框架，而非单个高炉预测模型。高炉是首个工业案例；Agent 负责理解/规划/协调，专业算法负责计算，验证层负责约束/准入/回退。

## 阶段状态

| 阶段 | 状态 | 证据/边界 |
|---|---|---|
| P0 数据与协议 | 已完成 | 数据审计、SHA-256、时间可用性假设、因果特征、时间切分 |
| Phase 1 Foundation | 已完成 | 5 个模型、初始 6 个算子、两种标签延迟场景的完整基线 |
| Phase 2 Transfer / E1–E2 | 已完成 | 10 个独立兼容性任务；T0–T6、5 档目标预算、3 个种子、2 种标签延迟 |
| Phase 3 Adaptation / E3 | 已完成 | 5 类缺失机制、4 档比例、3 种子、2 种标签延迟、132 个 scenario/延迟；M0–M7、风险–覆盖率、拒绝、区间、Bootstrap |
| Phase 4 Intelligence / E4 | 已完成 | 特征稳定性、受控诊断、区间/概率校准、算子选择；历史 E4 运行未配置 LLM，独立字面对照见下文 |
| Phase 5 Lifecycle / E5 | 已完成 | S0–S5、6 类受控事件、2 种标签延迟、3 个种子、影子/准入/版本/监控/回退；42 项测试通过 |
| E6 消融/泛化/效率 | 已完成（单设备、受控） | A1–A9、3 个滚动折、5 个模型家族、工况代理、成本/时延、51 项测试；历史 E6 未配置 A8 字面 LLM，外部仅准备度 |
| P3-A 体系集成与通用契约 | 已实现并运行（合成） | 六职责模块统一入口、工具注入、独立门控/回退、两类合成领域、10 场景、3 种子；原 69 项测试及后续回归保留 |
| P3 真实算法系统接入 | 已实现并运行（Mendeley 单设备） | 同一 `ToolProvider` 接 E2/E3/E4/E5；四分时间切分、2 种标签延迟、4 类场景、14 次运行；84 项全量测试 |
| P3-B 真实外部验证准备 | 证据清单已完成；实验阻塞 | ZJU 目标种类已由公开证据识别为铁水硅含量；目标单位、共享特征/测点、传感器时间、标签发布、时区、预测时域仍未满足；未训练/未合并 |
| 字面 LLM 算子对照（新增独立运行） | 已接入并验证；仅 8 个合成任务 | 服务探针返回 `OK`；8/8 计划正确、8/8 本地执行成功；A0/A8 同为 8/8，无相对规则收益证据；不把它当作迁移/缺失/生命周期收益 |
| Agentic v2 框架重建与反馈优化 | 已实现并运行 | 结构化规划/执行反馈/独立门控、A0–A9 合成、真实迁移/缺失反馈网格、真实工作流回放、E1 与原 E6 独立参考复跑；历史 107 项测试 |
| 本轮研发/性能审查 | 已实现并运行 | 20% 缺失比例与真正 MICE 基线补齐、历史 E2 逐行预测补导出、H7 候选 wall/CPU/RSS 准入、E1–E6/v2 性能审计、原稿 Figure 1–7 + 6 张补充、Table 1–6；116 项测试 |
| 2.1 反馈闭环与稳定回退 | 已实现并运行 | 训练 OOF 残差、F0/F1/F2/F3、多轮失败扩展、持久化时间过滤知识、稳定固定 B1、影子优先准入；真实 4 组（2 延迟×2 折）、合成 18 运行、6 张出版级图；初始负结果与探索性复评分开保存；全量回归 168 项 |
| 2.1 独立合成种子复核 | 已实现并运行 | 冻结策略 SHA 校验；全新种子 201–205，与原 101–103 不重叠；30 反馈 + 30 运行门控、2 图；clean 1/5 非回退、sensor_noise F3 5/5 不优于 F0；不访问真实数据、外层验证或最终测试 |

## 已完成证据

- Phase 1：`reports/phase1/PHASE1_REPORT.md`、`baseline_metrics.csv`、`model_registry.json`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- Phase 2：`reports/phase2/PHASE2_REPORT.md`、`e1_results.json`、`e2_results.json`、`e2_summary.csv`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- Phase 3：`reports/phase3/PHASE3_REPORT.md`、`e3_results.json`、`e3_detail.csv`、`e3_summary.csv`、`e3_risk_coverage.csv`、`e3_risk_coverage_summary.csv`、`e3_block_bootstrap.json`、`e3_test_predictions.csv.gz`。
- Phase 4：`reports/phase4/PHASE4_REPORT.md`、`e4_results.json`、`e4_diagnosis_summary.csv`、`e4_uncertainty_summary.csv`、`e4_operator_summary.csv`、`e4_diagnosis_predictions.csv.gz`。
- Phase 5：`reports/phase5/PHASE5_REPORT.md`、`e5_results.json`、`e5_summary.csv`、`e5_drift_events.csv`、`e5_decisions.csv`、`e5_post_deploy.csv`、`e5_rollbacks.csv`、`e5_model_cards.csv`、`e5_predictions.csv.gz`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- E6：`reports/phase6/PHASE6_REPORT.md`、`e6_results.json`、`e6_statistics.csv`、`e6_efficiency.csv`、`e6_resources.csv`、`e6_lifecycle_predictions.csv.gz`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- P3：`reports/p3/P3_REPORT.md`、`p3_results.json`、`p3_system_detail.csv`、`p3_system_summary.csv`、`p3_external_checks.csv`、`p3_knowledge.csv`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- P3 真实数据：`reports/p3_real/P3_REAL_REPORT.md`、`p3_real_results.json`、`p3_real_summary.csv`、`p3_real_detail.csv`、`p3_real_predictions.csv.gz`、`run_manifest.json`、`trace.jsonl`、`test_results.txt`。
- P3-B 外部准备：`reports/p3_external/P3_EXTERNAL_READINESS.md`、`p3_external_readiness.json`、`p3_external_checks.csv`、`p3_external_feature_candidates.csv`、`p3_external_actions.csv`、`run_manifest.json`、`trace.jsonl`。
- `artifacts/phase1/`：10 个模型工件（5 个模型 × 2 种标签延迟场景）。
- Agentic v2：`reports/agentic_v2/AGENTIC_V2_REPORT.md`、`agentic_synthetic_results.json`、`agentic_real_focused_results.json`、`agentic_real_replay_results.json`、`e1/` 与 `e6_reference/`；架构见 `docs/AGENTIC_V2.md`。
- 本轮性能审查：`reports/performance_audit/PERFORMANCE_REPORT.md`、`TABLES.md`、`performance_metrics.csv`、`observed_vs_predicted.csv.gz`、`holdout_statistics.csv`、`prediction_audit.csv`、`historical_e2_test_predictions.csv.gz`、`figures/FIGURE_GALLERY.html` 与 `figures/FIGURES.pdf`。

## 当前研究发现（不夸大）

- E1：完整能力画像 + 规则/确定性规划在人工基准上均达到 1.0；M4 与 M5 相同，不能据此声称 Agent 优于规则。
- E2：当前同设备时间切分中，直接迁移 T1 在全部 10 个延迟×预算场景中取得最低或并列最低测试 RMSE；部分自适应策略出现负迁移。
- E3：M7 在验证集上选择 KNN 用于所有缺失状态；测试强制输出与固定 M2 完全相同。拒绝存在风险反升案例，不能宣称普遍更安全。
- E4：D3 在受控诊断基准上 F1 略高于 D1/D2，但差异小且单切分；目标偏移检测延迟约 92–110 行。O2/O3 算子选择相同；随机 Top-k 可优于稳定 Top-k。
- E5：S3 在线残差基线在当前四个延迟×场景中 RMSE 最低（约 .1325–.1524），S5 在四个场景中均低于 S4，但通常仍不优于 S0；这不是 Agent 普遍增益证据。
- E5：漂移 F1 约 .509/.544，clean 误报率约 19.7%/20.0%；输入质量专用信号可检测，但总体告警可能在事件前已存在；目标分布变化的残差专用信号未检测到，不能声称诊断正确。
- E5：S5 固定窗口错误更新率与完整活跃期错误更新率可显著不同；回退可缓解后期失败，但存在失败案例。S4/S5 为确定性规划器，非 LLM。
- E6：A0 在 4/4 个生命周期条件中点估计低于 S4、A5（无门控）、A7（无回退）；S3 在线基线在 4/4 个条件中低于 A0（Holm 显著），S0 在 4/4 个条件点估计低于 A0 但 Holm 均不显著。迁移 A3 固定直传在 9/10 个预算×延迟条件低于 A0、另 1 个并列，不能宣称能力规划或迁移 Agent 普遍增益；A0 在 30/30 个缺失条件点估计低于固定 Median。
- E6：历史运行的 A8 是确定性→固定规则代理，字面 LLM→规则未配置；A9 计划正确 100%、执行 0、下游不可用。ZJU 外部数据仅准备度审计，不能声称跨设备泛化。
- 新增独立字面 LLM 算子对照：`reports/llm/LLM_BENCHMARK.md`；8/8 计划正确、8/8 本地工具执行成功；A0/A8 同为 8/8，LLM 平均规划约 2.037 秒，不能据此声称相对规则收益。未发送工业数据。调试轮见 `reports/llm/RUN_HISTORY.md`。
- P3-A：统一六职责模块与可注入专业工具；合成 blast-like / fermentation-like 夹具验证契约、门控、拒绝、工具失败和回退。它不是跨设备/跨工艺证据，也不是 LLM 收益。
- P3 真实数据：同一入口复用 E2 迁移、E3 分组缺失/规划、E4 D3/不确定性、E5 候选/影子/准入/因果监控/回退。受控可恢复偏移在两种延迟下均通过影子后回退；controlled_stress 的 E3 拒绝 200/2488 行；clean 上 D3 自然 covariate 告警未验证，受控目标偏移未被标为 `target_shift`。单设备时间迁移不是跨设备。
- P3-B：目标种类已用官方论文/仓库及本地表头/代码证据识别；六项仍阻塞。共享特征仅为候选，`Fomer SI` 排除；门控要求双方时间协议，不能把 Mendeley 假设默认套到 ZJU。

## 当前限制

- 标签实际发布时间/时区未知；0 分钟和 120 分钟均为显式假设，不是现场事实。
- ZJU 数据仅审计，尚未用于训练或跨设备验证；目标种类已识别，单位/测点/时间/预测时域未验证。
- 迁移/缺失/诊断/生命周期规划器仍为确定性实现；新增独立字面 LLM 只验证 8 个合成算子任务，不代表上述模块的 LLM 收益。
- 人工缺失与受控诊断/漂移事件不等于真实传感器故障；当前无真实故障标签或跨设备证据。
- E5 是离线受控生命周期模拟；沙箱是进程隔离而非恶意代码安全边界；人工干预为 0，不能解释为真实部署人工负担。

## 下一步（严格按初始计划）

1. P3 真实算法已接入统一 `ToolProvider` 并完成 Mendeley 单设备端到端验证；继续保持合成契约与固定规则回归。
2. P3-B 已提供公开证据清单、候选特征和待确认材料；真实跨设备/跨工艺验证仅在单位、测点、双方时间协议和标签可用性满足后开展，当前仍阻塞。
3. 字面 LLM 已接入可选客户端并完成独立 8 任务验证；后续如需科学增益判断，应扩大独立任务、保留规则/工具/无 Agent 消融，并报告重复运行与成本。
