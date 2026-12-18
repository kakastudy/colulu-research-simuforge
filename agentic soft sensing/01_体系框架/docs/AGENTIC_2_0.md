# Agentic Soft Sensing 2.0：框架、方法与实验协议

> 依据：`/home/user/uploads/Agentic_Soft_Sensing_2.0_升级计划方案.md`。本文件是研究版工程升级，不覆盖历史 E4/E6、P3、v2、原研究审查、论文或博客。2.0 E1–E8 与历史 E1–E6 定义不同；历史 E1 检索、E2 时间迁移、E3 缺失、E4 诊断、E5 生命周期、E6 消融。

## 1. 升级目标与边界

2.0 从“模型管理与迁移”扩展到“软测量能力自主发现、构建、迁移与演进”。近期优先解决初始模型/算子精度不足：先做 E1 可预测性诊断，再做 E2 特征发现、E3 模型研发。新增能力必须与固定基线、人工特征、有限自动搜索及消融对照；不预设 Agent 或 LLM 一定更好。

当前真实证据仅覆盖 Mendeley 单资产时间外切分。0/120 分钟标签延迟为显式假设；ZJU 未训练、未合并。合成已知真值与受控迁移/运行实验不代表跨设备、跨工艺、现场故障或生产安全。

## 2. 六类核心模块与九类职责

| 核心模块 | 职责与实现 |
|---|---|
| Predictability Discovery | 数据/标签质量、时间可用性、残差时序、特征信息量、工况块统计；`discovery/diagnosis.py` |
| Autonomous Model Discovery | 训练集特征排序、验证集选择、固定/人工/自动/假设驱动候选；`discovery/features.py`、`models.py`、`experiments.py` |
| Process-aware Modeling | 版本化压力平衡、温度组、气体/氧气比率；合成已知方程灰箱参考；`capability.py`、`synthetic_experiments.py` |
| Capability-aware Adaptation | Direct Transfer → Input Adaptation → Feature Reconstruction → Model Adaptation → Model Reconstruction → Reject/Fallback；`transfer.py` |
| Runtime Intelligence | 受控漂移检测、延迟标签、在线残差、门控与因果回退；`runtime.py` |
| Independent Verification & Evolution | 选择与测试分离、独立门控、版本化能力包、模型工件与审计；`workflow.py`、`capability.py` |

职责分工：Orchestrator 负责预算/调度；Data Intelligence 检查契约；Predictability 提出低精度原因假设；Feature Discovery 生成时滞/动态特征；Model Architect 比较模型；Process Knowledge 管理语义/约束；Adaptation 选择迁移层级；Runtime 监控状态；Independent Validator 独立准入。职责可由确定性模块实现，不要求九个 LLM。

### 编排库

- 默认 `--backend auto`：若安装 LangGraph，则使用 `StateGraph`；否则使用等价的本地确定性状态机。
- 可选安装：`pip install -e '.[automl,orchestration,visualization]'`。本轮实际测试 LangGraph 1.3.3；Python 3.10+，项目依赖声明为 `langgraph>=0.2,<2`。
- LangGraph 是编排库，不是 LLM。默认不联网；如显式 `--llm`，仅发送白名单聚合诊断与假设 ID，不发送工业数据行、标签、报告或凭据。输出必须符合白名单，失败回退规则。
- Independent Validator 是强制节点，规划器不能关闭；2.0 研发门控最多给出 `shadow_only`，不授权生产部署。

## 3. 数据与防泄漏协议

1. 复用 v1 因果特征构建器：预测起点为目标时间前 60 分钟；传感器延迟假设为 0；标签满足 `target_time + release_lag <= origin` 才可用。
2. 0/120 分钟先对齐共同目标，再按 70/15/15 时间顺序切分；不使用未来标签或未来传感器。
3. 新时滞、滚窗、差分及工艺特征只读取 forecast origin 及之前的原始过程/已发布标签。滚窗要求最少覆盖；滞后查找拒绝超过 2 小时陈旧值。
4. 特征排序、预处理、模型选择与阈值选择只使用训练/验证；最终测试只在独立验证节点评价冻结候选。测试不能反向修改假设、特征或模型。
5. 固定基线 PLS、Ridge、Persistence、Random Forest 与历史 T1/KNN/S3 证据保留；新实验不覆盖历史报告。
6. 每次运行记录数据/源码/配置哈希、种子、切分、假设、候选、耗时、门控、测试访问标记与能力包版本。

## 4. 特征与模型方法

### 特征算子

- 基础：v1 `latest`、6 小时均值、已发布标签历史。
- 动态：1/3/6/12 小时传感器滞后、3/12 小时均值与标准差、1/6 小时差分。
- 标签：第二/第三历史标签、6 标签均值、3/6 标签标准差、3 标签趋势。
- 工艺假设：`dP-dPu-dPl`、`H2/CO2`、`Fo/(60*Fb)`、Tt/Tp 温度组均值与极差。`R` 单位未知；不得用于外部映射。
- 每个算子记录版本、依赖、单位、因果性及知识来源。训练集关联与四块稳定性仅用于排序，不解释为因果重要性。

### 对照与搜索

- 固定：Persistence、Ridge、PLS（n_components=8，scale=false）、Random Forest。
- 人工参考：预定义 Th/Fb/CO2/H2/dP/R 的滞后、滚窗、差分、标签与工艺特征；不是独立专家标注。
- AutoML 风格：项目内有界 scikit-learn 搜索，比较固定特征组与树模型；不是外部 AutoML 产品。
- Agent 假设驱动：诊断生成白名单假设，选择标签/传感器滞后/滚窗/工艺特征；候选与预算由确定性工具执行。
- 默认预算：最多 48 个动态候选、14 次搜索试验、96 个特征、900 秒搜索；固定基线不计入搜索试验。树模型用种子 42/43/44；确定性模型用 42。
- 选择使用验证 RMSE，若相对验证集上最强固定基线的改善不足 0.5%，保持该固定基线；固定 PLS 同时保留为历史参考。该阈值为研发门控，不是现场部署阈值。

## 5. 统一能力资产

`Capability = Observation + Feature + Model + Operator + Process Knowledge + Strategy + Evidence`。

每个资产记录数据/资产/目标/单位/时域、特征依赖与版本、模型参数与工件哈希、算子版本、工艺知识来源、迁移顺序、预算、独立门控、验证/测试证据、失败边界及跨设备状态。迁移优先 Direct Transfer；只有契约和证据允许才进入输入适配、特征重构、模型适配、重建，证据不足则拒绝/回退。

## 6. 实验矩阵与执行范围

| 实验 | 实现与评价 | 当前范围 |
|---|---|---|
| E1 可预测性诊断 | 8 类已知真值扰动：缺失、噪声、标签噪声、时间错位、隐藏滞后、潜在状态、工况变化；真实训练/验证质量与残差 | 合成 holdout 种子 101/102/103；真实单资产诊断 |
| E2 自主特征发现 | 原始、人工、自动、假设驱动特征；固定 Ridge 对照；训练相关性与稳定性 | 真实 Mendeley 0/120 分钟 |
| E3 自主模型研发 | 固定 PLS/Ridge/Persistence/RF、人工、AutoML 风格、Agent；验证选择与独立测试 | 真实 Mendeley 0/120 分钟；不声称字面 LLM 收益 |
| E4 工艺知识融合 | 已知方程仿真：原始、数据滞后、工艺特征、灰箱 oracle；真实工艺特征对照 | 灰箱只在合成已知方程上验证 |
| E5 多阶段与突变 | 受控漂移/恢复、可观测合成工况路由、事件 F1、检测延迟、恢复行为 | 合成；真实未见工况未验证 |
| E6 能力迁移 | 契约层分层决策、缺失插补、目标偏移适配、负迁移检查 | 合成；不等于跨设备/跨工艺 |
| E7 长期运行与安全演进 | 延迟标签、在线残差、门控、因果回退 | 合成；不代表现场安全或审批 |
| E8 Agent 贡献消融 | 完整确定性 Agent、固定规则、无诊断、无特征发现、无模型搜索、无 Agent、无验证器沙箱反例、迁移规划消融；工艺知识用独立已知方程场景 | 合成；固定规则并列必须报告 |

## 7. 阶段映射与当前完成度

| 升级阶段 | 本轮落地 | 仍需补充 |
|---|---|---|
| P1 模型诊断基础 | 真实训练/验证诊断、固定基线复现、8 类已知真值仿真 | 真实故障/专家标签、外部数据门控 |
| P2 自主模型研发 | 因果特征算子、14 个有界搜索配置、手工/AutoML 风格/Agent 对照、独立测试 | 更大独立时间段、嵌套验证、成本与稳定性扩展 |
| P3 能力资产与迁移 | 版本化能力包、模型工件哈希、分层迁移契约与合成 E6 | 真实跨设备/跨工艺映射与授权 |
| P4 动态运行与治理 | 合成 E5 路由、E7 延迟标签/门控/回退、E8 无门控沙箱反例 | 真实工况标签、人工审批、生产运行资源 |
| P5 系统集成 | LangGraph/本地状态机、强制独立验证、轨迹与报告、全量测试 | 真实端到端部署与长期运行证据 |

## 8. 完整对比与消融矩阵（新增）

- 入口：`python run.py discovery-matrix --suite all --backend auto`；默认输出 `reports/upgrade_2_0/full_matrix/`，不覆盖原始冻结测试报告。
- 外部 AutoML：可选依赖 `flaml[automl]`；真实嵌套每次 8 秒、种子 42/43/44，估计器 `lgbm/rf/extra_tree`；合成 E8 每次 4 秒。未安装时完整矩阵明确报错并提示安装，不静默降级成项目内搜索。
- 真实 E2/E3/E6/E7/E8：先仅用时间元数据计算共同目标及原始 70% 边界，再在特征构建前剔除外层标签；只使用原始训练段内的两个扩展窗口折。每折训练→内层验证→未来 holdout；两个 holdout 不重叠，原始外层验证与最终测试不参与新一轮选择或评价。
- E1：固定规则、统计诊断、混合 Agent、已知真值对照。E4：原始、数据滞后、工艺特征、非负约束、灰箱 oracle。E5：稳态/负荷/阶段/慢漂移/突变/恢复、全局、S3、漂移后重训、固定多模型 oracle、动态路由。
- E6：T1 直传、T2 微调、T3 对齐、T4 CORAL、T0 重训、M2 KNN、能力规划；目标标签预算 0/20/100/200，输入增加/减少/重构、负迁移、恢复率、适配时间。真实另测 A0 E3 资产的同设备受控缺失/重构；人工资产与 A0 资产分开报告。
- E7：静态、S3 在线残差、无门控错误更新、影子、完整门控；标签延迟 0/3/6 行，错误更新率、回退成功、覆盖率与可用率。真实部分为同设备嵌套 holdout 上的受控错误更新，不是现场故障。另报告名义 95% 的预测区间覆盖（合成用预评估训练残差校准，真实用内层验证残差），区分候选覆盖与区间覆盖。
- E8：A0 完整 Agent、A1 无诊断、A2 无特征发现、A3 无模型搜索、A4 无工艺知识、A5 无验证器、A6 无迁移规划、A7 外部 FLAML、A8 固定规则、A9 无 Agent。真实 A6 使用与 A0 相同的 E3 选中资产，比较关闭/开启迁移规划；A5 关联 E7 受控错误更新与独立门控。
- 体系演示：Orchestrator、Data、Predictability、Feature、Model、Process、Adaptation、Runtime、Independent Validator 全部进入状态图；Capability 是工具步骤。正常路径与特征工具失败路径均运行，失败后独立验证器仍执行并保持基线。

## 9. 复现入口

```bash
python run.py discovery --suite all --backend auto
python run.py discovery --suite real --dev-only --backend local --output /home/user/.cache/agentic_soft_sensing/discovery_real_dev
python run.py discovery --suite synthetic --backend langgraph --output /home/user/.cache/agentic_soft_sensing/discovery_synthetic_dev
python -m pytest -q -o addopts=''
```

输出默认位于 `reports/upgrade_2_0/`：报告、候选/测试 CSV、逐行预测、诊断、特征注册、能力包、模型工件、图、轨迹与 manifest。历史目录不覆盖。开发或仅合成复跑建议使用上面的独立输出目录，避免覆盖正式 2.0 结果。
