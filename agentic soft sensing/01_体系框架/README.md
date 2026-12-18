# Agentic Soft Sensing 研究工程

> **初始目标不变：搭建一整套通用、可扩展、可验证的 Agentic Soft Sensing 体系框架。** 高炉是首个工业验证案例，不是研究边界。Agent 负责理解、规划、协调与解释；专业算法负责可验证计算；独立验证层负责约束、准入与回退。

## 当前状态

**P0、Phase 1–5、E6 与 P3 历史实验已完成。v2 已重建结构化 Agentic 工作流、执行反馈、A0–A9 消融与开发/holdout 反馈优化，并在 Mendeley 单资产上运行真实迁移/缺失对照与工作流回放；P3-B 外部验证仍阻塞。新增 2.0 研究升级：初始模型诊断、特征/模型发现、能力资产、受控迁移与运行实验；完整对比/消融矩阵与真实嵌套 E8 已补齐，详见下节。** 字面 LLM 已接入可选 OpenAI 兼容客户端；默认不联网。v2 详见 `docs/AGENTIC_V2.md` 与 `reports/agentic_v2/AGENTIC_V2_REPORT.md`；历史状态见 `PROJECT_STATUS.md`，原稿交叉审查见 `reports/RESEARCH_AUDIT.md`。

## 2.0 升级（新增，历史证据保留）

基于 `../uploads/Agentic_Soft_Sensing_2.0_升级计划方案.md`，新增独立的初始模型研发与安全演进模块：可预测性诊断、因果特征发现、模型搜索、工艺知识、能力资产、分层迁移、运行监控与独立验证。历史 `reports/phase*`、`reports/agentic_v2`、论文与博客不覆盖。

```bash
python run.py discovery --suite all --backend auto
python run.py discovery --suite real --dev-only --backend local --output /home/user/.cache/agentic_soft_sensing/discovery_real_dev
python run.py discovery --suite synthetic --backend langgraph --output /home/user/.cache/agentic_soft_sensing/discovery_synthetic_dev
pip install -e '.[automl,orchestration,visualization]'  # FLAML 外部 AutoML、LangGraph 与图表；不安装编排时 auto 回退本地状态机
python run.py discovery-matrix --suite all --backend auto  # 完整 E1–E8；不重新打开原始最终测试
```

- 2.0 架构与实验协议：`docs/AGENTIC_2_0.md`
- 2.0 原始冻结测试报告：`reports/upgrade_2_0/UPGRADE_2_0_REPORT.md`
- 2.0 完整对比/消融报告：`reports/upgrade_2_0/full_matrix/FULL_MATRIX_REPORT.md`（真实嵌套 E2/E3/E6/E7/E8 + 合成 E1/E4–E8 + 体系演示）
- 真实 E1–E3：Mendeley 单资产，训练/验证选择，最终测试只评价冻结候选；固定 PLS/Ridge/Persistence/RF 保留。
- 完整矩阵新增真实嵌套 E8、外部 FLAML AutoML、E5 漂移后重训、E6 T1/T2/T3/T4/T0/KNN、E7 无门控/影子/门控及 95% 预测区间覆盖对照。真实 E6/A6 使用与 A0 相同的 E3 资产。真实跨设备、跨工艺与现场安全仍未验证；默认不联网。
- 最新 2.0 全量回归：`154 passed`；完整矩阵 18 表、4 图、112 个真实候选拟合、4 个能力资产。

## 2.1 反馈闭环与稳定回退（新增）

```bash
python run.py discovery-feedback --suite all --backend auto
```

- 新增训练 OOF 残差诊断、F0/F1/F2/F3 多轮反馈、持久化时间过滤知识回写、稳定固定回退 B1、影子优先运行准入与因果回退。
- 真实 2 种标签延迟 × 2 个嵌套折（4 组）、18 个合成反馈运行、受控错误更新与 good_then_bad；A0/A8/A7 强对照、7 天配对块统计、6 张 300 dpi PNG + SVG/PDF。
- 真实 F3 相对历史 PLS 接近并列，且不优于 F0 原始排序；相对原 A0/B0 的改善主要来自稳定回退修正。初始负结果保存在 `reports/upgrade_2_0/evolution_initial/`，稳定版本为 `reports/upgrade_2_0/evolution/EVOLUTION_REPORT.md`。
- 全量回归 `168 passed`；详见 `docs/AGENTIC_2_1.md`。同一嵌套 holdout 的策略复评标为探索性，不是独立确认。外层验证/最终测试未重新打开，跨设备/现场安全仍未验证。

追加独立合成种子复核（不访问真实数据）：

```bash
python run.py discovery-confirmation --seeds 201,202,203,204,205 --backend auto
```

输出位于 `reports/upgrade_2_0/evolution/confirmation/`：30 个反馈运行、30 个运行门控运行、2 张 300 dpi 图；与原三种子不重叠，并校验核心策略 SHA 未变化。`clean` 出现 1/5 非回退例外，`sensor_noise` 的 F3 在 5/5 种子上不优于 F0；不是跨设备或现场确认。

## 目录

- `configs/`：研究配置、数据源、模型能力画像、30 个算子契约、E1–E6、P3 配置。
- `src/agentic_soft_sensing/`：数据、模型/算子、评估、编排、验证、注册表、迁移、缺失适配、智能诊断与生命周期模块。
- `tests/`：测试覆盖防泄漏、兼容性、切分、数据完整性、输出门控、迁移、缺失、诊断、沙箱、准入、回退、运行约束、逐行核对与 v2 状态机/隐私/反馈。
- `reports/phase1/`：数据审计、基线指标、模型注册、运行清单、追踪日志与阶段报告。
- `reports/phase2/`：E1 检索、E2 迁移、负迁移、策略选择与运行清单；新运行可导出 E2 逐行预测。
- `reports/phase3/`：E3 缺失机制、M0–M7、风险–覆盖率、拒绝、区间、Bootstrap 与逐行预测。
- `reports/phase4/`：E4 特征稳定性、受控诊断、不确定性、算子选择与逐行证据。
- `reports/phase5/`：E5 S0–S5、漂移事件、影子/准入、错误更新、版本、回退、门控/沙箱压力测试与逐行预测。
- `reports/phase6/`：A1–A9、滚动折、工况代理、模型家族、配对统计、效率、外部准备度与生命周期逐行预测。
- `reports/p3/`：六职责统一入口、合成跨配置契约、外部门控、版本/回退与知识反馈。
- `reports/p3_real/`：E2–E5 真实算法统一入口、Mendeley 单设备四分时间切分、受控缺失/漂移/回退、逐行预测与外部门控。
- `reports/p3_external/`：P3-B 公开证据、原始审计、六项剩余阻塞、候选特征与待确认材料；仅准备，不训练/不合并。
- `reports/agentic_v2/`：新框架、合成 A0–A9、真实迁移/缺失反馈网格、真实工作流回放、E1 与原 E6 参考复跑；不覆盖历史报告。
- `reports/performance_audit/`：本轮研究回溯、E1–E6/v2 实测与预测、逐行核对、holdout 统计、原稿 Table 1–6、13 张 SCI 风格图（PNG/SVG/PDF/离线 HTML）。
- `artifacts/phase1/`：已训练模型工件与哈希。
- `docs/`：架构、数据协议、实验协议、决策记录与证据台账。

## 数据位置

默认读取工作区已下载数据：`../data/`。如迁移工程到其他位置，可传入 `--data-root /path/to/data`。Mendeley 为首个单设备基准；ZJU 为另一个公开来源，当前仅审计，尚未用于训练或跨设备验证。数据许可与来源见 `../data/README.md`。

## 运行

```bash
cd /home/user/agentic_soft_sensing
python run.py audit
python run.py registry
python run.py phase1
python run.py phase2
python run.py phase3
python run.py phase4
python run.py phase5
python run.py phase6
python run.py p3
python run.py p3-real
python run.py p3-external
python run.py agentic-ablation
python run.py agentic-real
python run.py agentic-replay
python run.py agentic-e1
python run.py agentic-report
python run.py agentic-evaluate
python -m pytest
python run.py status
python run.py llm-status
python run.py llm-probe
python run.py llm-benchmark
```

`agentic-evaluate` 为离线性能审计与绘图入口；首次安装可用 `pip install -e '.[visualization]'` 安装 Matplotlib。图表不依赖外部网络或 CDN。

字面 LLM 对照默认关闭；`python run.py phase4 --llm` 或 `python run.py phase6 --llm` 才会访问配置的服务。API 密钥不写入项目文件；可用 `LLM_API_KEY` 环境变量或本地 owner-only credential 文件。独立 8 个合成算子任务的真实服务结果见 `reports/llm/LLM_BENCHMARK.md`，调试轮与证据边界见 `reports/llm/RUN_HISTORY.md`；配置详见 `docs/LLM_INTEGRATION.md`。

或安装后使用 `agentic-soft-sensing` 命令：

```bash
pip install -e . --no-build-isolation
agentic-soft-sensing phase1
agentic-soft-sensing phase2
agentic-soft-sensing phase3
agentic-soft-sensing phase4
agentic-soft-sensing phase5
agentic-soft-sensing phase6
agentic-soft-sensing p3
agentic-soft-sensing p3-real
agentic-soft-sensing p3-external
```

## Phase 1 交付

- 机器可读的 Model Card / Operator Manifest、统一输入输出契约、注册与版本管理。
- 因果特征：每个 Si 目标在其前 60 分钟做预测；只用该时刻及之前可用的传感器与历史标签。
- 标签发布时间未知：同时报告 0 分钟（乐观假设）与 120 分钟（敏感性假设），不把假设当作现场事实。
- 固定 70/15/15 时间切分；插补与标准化只在训练集拟合；固定种子与完整运行清单。
- Persistence、Ridge、PLS、RBF SVR、Random Forest 基线；不在测试集调参。

## Phase 2 交付

- E1：10 个独立人工定义兼容性任务，M1–M5；M4 为确定性能力规划模块，不是 LLM。
- E2：同设备时间迁移，T0–T6；目标标签预算 0/1/5/10/20%，3 个种子，2 种标签延迟。
- 记录负迁移、策略选择正确率、运行耗时、时间切分及失败案例；Oracle 仅用于事后分析。

## Phase 3 交付

- E3：MCAR、连续故障、结构性缺失、重要性驱动与联合缺失；4 档比例、3 种子、2 种标签延迟。
- M0–M7：干净输入上界/严格拒绝、Median、KNN、MICE、固定子集、专用模型、固定规则、确定性能力规划。
- 风险–覆盖率、拒绝、全样本/接受样本误差、区间覆盖、过度自信、不安全接受、7 天时间块 Bootstrap。
- M7 在验证集选择 KNN；测试强制输出与 M2 完全相同，不能声称 Agent 相对 KNN 增益。

## Phase 4 交付

- E4：特征稳定性、5 类受控诊断事件、区间/概率校准、8 个算子任务；D0–D3、U0–U3、O0–O3。
- D3 在当前受控诊断基准上 F1 略高于 D1/D2；目标偏移检测延迟接近事件末尾。O2/O3 相同；字面 LLM 对照需显式 `--llm`，默认不运行。

## Phase 5 交付

- E5：S0 静态、S1 周期、S2 规则、S3 在线残差、S4 影子、S5 独立准入与回退；6 类受控事件、3 个种子、2 种标签延迟。
- 因果标签发布、固定 750/50 训练/影子窗口、独立准入、逐行输出回退、版本指纹/Model Card、监控与稳定版本回退。
- S3 在当前四个场景中 RMSE 最低；S5 在四个场景中均低于 S4，但通常未优于 S0。S5 可拦截错误候选并回退，但存在失败案例；不能声称普遍 Agent 增益。

## E6 交付

- A1–A9；3 个滚动不重叠测试折、5 个目标标签预算、5 类缺失、5 个模型家族与工况代理。
- A0 点估计在 4/4 个生命周期条件中低于 S4/A5/A7；S3 在线基线在 4/4 个条件中低于 A0（Holm 显著）。A8 为规则代理，A9 不执行数值工具。
- 7 天配对时间块 Bootstrap、Holm、CPU/内存、预测/规划/算子/迁移/重构成本；ZJU 仅准备度审计。

## P3 交付

- P3-A：六职责模块统一闭环、声明式领域契约、可注入专业工具、独立准入、版本/回退与结构化知识反馈。
- 两个合成领域、10 个受控场景、3 个种子、`coordinated` 与弱安全规则对照；不是跨设备/跨工艺或 LLM 收益证据。
- P3 真实数据接入：`RealTools` 复用 E2 迁移、E3 分组缺失/规划、E4 因果诊断/不确定性、E5 候选/影子/准入/监控/回退；同一 Mendeley 资产，train/validation/shadow/test 四分时间切分，0/120 分钟标签延迟假设。
- P3-B：官方论文/仓库证据已确认 ZJU `SI` 为铁水硅含量（仅目标种类）；单位、共享特征/测点映射、传感器时间、标签发布、时区及预测时域仍阻塞。`p3-external` 输出证据清单与待确认材料，不训练、不合并。

## 后续顺序

E2/E3/E4/E5 真实算法已接入统一 `ToolProvider`；P3-B 已完成公开证据与门控准备，外部实验仍需先满足单位、共享特征/测点、时间与标签协议。Mendeley `latest__R` / `mean6h__R` 的单位显式未知，已知单位严格检查。字面 LLM 已接入可选客户端，需显式运行 `llm-benchmark` 或 `--llm`，不能把配置存在当作收益证据。
