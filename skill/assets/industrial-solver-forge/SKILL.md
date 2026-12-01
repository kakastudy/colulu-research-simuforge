---
name: industrial-solver-forge
description: 工业求解器与仿真计算系统的研发、验证、上线与版本迭代方法论。以"小样本 + 第一性原理 + 渐近逼近 + 防幻觉审计"造求解器，以"契约 + 证据链 + 门禁 + 人守门"把它送进 SimuForge 工作台并持续治理。所有产出的仿真/决策系统统一归口为 SimDex（命名规范与 logo 见 references/16-naming-and-branding.md），logo 固定 simdex-logo.jpg。覆盖燃烧/化工/电力/水务/电池/结构/材料等领域的计算范式判别、领域包契约、stdio-json-lines 求解器协议、S1–S6 门禁与证据哈希、迭代闭环与 promote、帧与三层信息架构、Windows 受管启动六坑。
whenToUse: 要为一个工业/科学领域新建或升级求解器（动态 ODE/DAE、PDE 场、流程模拟、参数反演、状态估计、优化调度）；要把求解器挂进 SimuForge 工作台受管运行并过门禁；要让 Agent 自主迭代求解器版本；要诊断"指标好看但守恒破了""说跑起来了其实没通""迭代连不上客户端""面板看不出重点"这类跨层故障；要把一套已成功的仿真系统迁移到另一个领域。
---

# 工业求解器锻造 · 主入口

> **一句话**：先钉契约，再写物理，再用门禁证明，最后才让人放行。
> 顺序颠倒一次，就得推倒重来一次。

本 skill 是一套**可执行的方法论 + 可复制的骨架**，不是一个知识库。你不需要读完它——
按下面的路由表跳到当前该做的那一步。

---

## 0 适用 / 不适用

**适用**：有明确物理/化学/工艺机理、需要逐帧回放或在线决策的系统；求解器会被反复替换/调参/升级；
希望 Agent 参与迭代但不允许它自己宣布"通过"。

**不适用**：纯展示型大屏（无守恒约束、无门禁）；一次性数值实验（不需要版本链与证据链）；
纯统计建模且没有物理约束的场景（那用常规数据科学流程即可）。

---

## 1 五条公理（不可交易，冲突时以此仲裁）

| # | 公理 | 判据 |
|---|---|---|
| **A1** | **契约先行** | 没有 `domain.json`（变量/单位/守恒/门禁）不写第一行求解器代码 |
| **A2** | **证据哈希** | 任何"通过"必须能指到 `runId + metricsHash + gateId`；指不到 = 未通过 |
| **A3** | **硬约束不可交易** | 守恒 / 热力学 / 有限性 / 物理域是一票否决，**不许为压 RMSE 而调阈值** |
| **A4** | **人守门** | promote 只能人工会话发起；Agent 只能生产候选、跑门禁、提名 |
| **A5** | **失败可读** | 拒绝/降级/未通过都要给"哪条判据、差多少、下一步做什么" |

配套三条工程纪律：**磁盘即事实**（状态在文件里，不在对话里）、**只增不改**（版本/数据集/门禁记录不可变）、
**单一事实源**（一次计算每时刻只有一个权威帧）。

---

## 2 十步路径（每步都有产物与门禁）

```text
0 定位      两层表（物理量→变量名/单位/量纲/角色）+ 守恒律 + 范式判别
1 契约      domain.json（变量/守恒/拓扑/门禁/场景）           → 门禁：三层同名探针差集为空
2 回声求解器 五操作 + 指标上行，物理暂时抄实测                  → 门禁：契约打通、run 能出 metricsHash
3 数据      画像 / 噪声底 σ / 派生量与拐点 / 时间块切分        → 门禁：σ 已标定，无时间泄漏
4 基线      零阶机理基线（理想反应器/集总/稳态）               → 门禁：基线跑通并有指标（它是后面所有改进的分母）
5 逼近      L1 微积分 → L2 参数反演 → L3 高阶物理 → L4 受控灰盒 → 门禁：层级升序 + 每轮记账
6 验证      四维：统计 / 收敛 / 守恒 / 外推；≥2 互异工况        → 门禁：S1–S6，硬门禁一票否决
7 上线      登记 manifest → run/batch → gate → 回写 gateEvidence → 门禁：哈希对齐
8 人审      promote（人工会话发起）                            → 门禁：actor=user + 8 条前置断言
9 观测与迭代 帧流 + 三层信息架构 + 迭代七步（白名单/限幅/复测）→ 门禁：相对基准不退化
```

阶段级的详细判据与反模式：**`references/02-solver-rd-workflow.md`**。

---

## 3 路由表：我在干什么，读哪一篇

| 你现在的处境 | 读这篇 |
|---|---|
| 刚接手，想搞清楚这套东西的整体逻辑 | `references/01-mental-model.md`（四层两链 / 七不变式 / 三类失败模式） |
| 要排研发计划、定阶段与门禁 | `references/02-solver-rd-workflow.md` |
| 数据很少 / 参数辨不出来 / 不知道该怎么升阶 | `references/03-small-data-first-principles.md`（可辨识性、分段、L1–L4） |
| 要写 `domain.json`、指标名对不上、要换领域 | `references/04-domain-contract.md` |
| 要写求解器、协议报错、入口起不来、重放不一致 | `references/05-solver-protocol.md` |
| 要过门禁、要证据、被 `gate_evidence_mismatch` 拦住 | `references/06-gates-and-evidence.md` |
| 要做版本迭代、要交接给 Agent、要 promote/回滚 | `references/07-iteration-and-promote.md` |
| 要做服务层与帧流、要看懂"看不见"这类故障 | `references/08-simulation-system.md` |
| 界面塞满数据抓不住重点 / 面板叠压 / 要做验收探针 | `references/09-ui-and-layout.md` |
| 启动弹黑窗、批处理 255、端口写死、产物陈旧 | `references/10-platform-pitfalls.md` |
| 要把这套东西搬到另一个行业 | `references/11-multi-domain.md`（范式判别树 + 九张领域卡片） |
| 要多 Agent 协作、要防"完成幻觉" | `references/12-agent-orchestration.md` |
| 想看一个真跑通的完整案例（含事故与修法） | `references/13-case-boiler.md`（锅炉燃烧决策支持系统） |
| 想快速自查"我是不是正在犯典型错误" | `references/14-antipatterns.md` |
| 要交付了，逐条打勾 | `references/15-checklists.md` |
| 要起名、放 logo、统一界面品牌 | `references/16-naming-and-branding.md`（SimDex 命名 + logo 触点 + 核对脚本） |
| 想 30 分钟内跑通最小闭环 | `references/00-quickstart.md` |

---

## 4 逼近阶梯一页（核心）

| 级 | 做什么 | 升级前提 | 不许做的 |
|---|---|---|---|
| **L1** | 宏量守恒 + 理想动力学 + 显式/Euler 子步 | —— | 跳过守恒直接拟合 |
| **L2** | 把拟合变成**有界数学规划**反演参数 | L1 残差已到平台 | 参数无上下界 |
| **L3** | 加被忽略的物理项（边界层/辐射/非理想/多相） | 参数顶到物理边界，或残差集中在特定区间 | 用 ML 代替物理项 |
| **L4** | 只对**残差**做灰盒（GPR/符号回归/小 PINN） | 交《白盒机理极限证明》+ 独立批准 | 端到端黑盒；无不确定度上报 |

**残差形状先诊断，再决定升阶**：常数偏置→查单位/标定；成比例→漏线性项；局部平滑→分段重切；
高频振荡→数值不稳定/混叠；缓慢单调→漂移或机理变了。

细节与"没有高级库时的退路"：`references/03-small-data-first-principles.md`。

---

## 5 工作台对象与工具（SimuForge）

**四类对象**：领域包 → 求解器版本 → run/batch + 门禁证据 → 控制计划。

| 要做的事 | 工具 | 关键纪律 |
|---|---|---|
| 看有哪些领域 | `simuforge_domain_inspect` | 不带 domain 列全部；带 domain 深入 |
| 登记数据 | `simuforge_dataset_register` → `_profile` → `_split` → `_check` | `_check` FAIL 的数据**不得**做 VALIDATED 证据 |
| 登记求解器 | `simuforge_solver_register{manifest, zone:'draft'\|'candidate'}` | 同名同版本拒绝覆盖 |
| 跑一次 | `simuforge_run{manifestPath, ticks, dt, spec, seed}` | 产出 `runId` 与 `metricsHash` |
| 跑工况矩阵 | `simuforge_batch{manifestPath, scenarios:[…≥2]}` | 单工况不算证据 |
| 判门禁 | `simuforge_gate{stage, runId, criteria}` | **只能给 runId，不能把数字喂进来** |
| 比版本 | `simuforge_compare{runIds, metrics}` / `simuforge_evaluate{runId, baselineRunId}` | `evaluate` 是自评，**不写门禁证据** |
| 画证据图 | `simuforge_plot{x,y,title}` | 写 `artifacts/plot-<hash>.svg` |
| 建看板 | `simuforge_panel_create{spec}` / `_update{panelId, spec}` | center 恰一个 `process-flow`；running/paused 时 update 一律 BUSY |
| 知识沉淀 | `simuforge_knowledge_write/query/conflicts` | 冲突未裁决 → 门禁降为 DEGRADED |

**三条接线事实（不知道就会误判）**：
1. 工具返回的是**一段文本**（`{text}`），`runId`/`metricsHash`/拒绝码都在文本里，不是结构化 JSON。
2. 拒绝统一是 `拒绝（<CODE>）：<message>`；看到它别当崩溃，按码改。
3. **工具面没有 promote / cancel / rollback**——这三件事只能在人工会话里做，Agent 不得自拟通道。

字段级契约：`references/06-gates-and-evidence.md` §7 与 `04`、`05`。
可跑的最小例子：`examples/boiler-demo/`（已实测：同参两跑 `metricsHash` 一致，S5 门禁 PASS）。

---

## 6 三道硬门禁 + 四条反幻觉审查

**硬门禁（任一 FAIL 即整体 FAIL，不做加权平均）**

1. **守恒**：质量/能量/元素残差 ≤ 阈值，且**逐帧上报**（不是末帧平均）。
2. **有限性与物理域**：无 NaN/Inf；浓度∈[0,1]、温度∈物理区间、效率∈[0,100]。
3. **证据对齐**：`manifest.gateEvidence.hash === gate.metricsHash`；否则视同未通过。

**四条反幻觉审查（监察视角，可直接当 checklist）**

1. **指标连坐制**：任何性能数字必须配"底层机理支撑"——改进来自哪个常数/哪一项物理项。没解释的纯数字提升判为过拟合。
2. **ML 准入**：先交白盒极限证明（残差饱和曲线 + 剩余残差物理归因），获批也只能灰盒。
3. **分段连续性**：边界 C⁰ + C¹，除非有相变潜热等物理解释。
4. **收敛硬校验**：`|Metric − Contract|` 真满足 + 连续 K 轮残差变化趋零 + 时间积分不违反守恒。

> **合法终止只有三条**：真收敛 / 达到理论极限（CRLB、Gibbs）/ 预算耗尽且交付历史最优 + 归因报告。
> "数据太少""趋势基本一致""再调也就这样"都不是终止条件，而是 `FORCE_CONTINUE` 的触发条件。

---

## 7 最小动作集（前 30 分钟）

```text
1. 读 examples/boiler-demo/{domain.json,manifest.json,solver.mjs} —— 看一个真跑通的形状
2. 抄 templates/domain.json，把你领域的变量/守恒/门禁写成第一版
3. 跑 scripts/scaffold.mjs --id <你的领域-id> --name "<显示名>" --out <目录> 生成骨架五件套
4. simuforge_solver_register 登记 → simuforge_run 跑 20 步 → 拿到 metricsHash
5. scripts/probe-metrics.mjs 查三层同名；scripts/verify-determinism.mjs 查确定性
6. 过了再写物理。顺序反了，你会同时 debug 契约和物理。
```

---

## 8 反模式速览（看到就停手）

1. 先写界面再想物理量 → 后面所有指标都对不上。
2. 指标名拼错 → 门禁**静默通过**（找不到指标 = 没有违规）。
3. 单工况 pass 就写"验证通过"。
4. 为了压 RMSE 放宽守恒阈值 → 模型退化成拟合器，外推必崩。
5. 把门禁数字自己算好喂进去 → 平台直接拒（`SIMUFORGE_IMMUTABLE`）。
6. 门禁过了但忘了回写 `gateEvidence.hash` → promote 必被拒。
7. 在 `stable/` 上就地改 → 证据链断裂。
8. 让 Agent 自己 promote / 脚本伪造 `actor:'user'`。
9. 往 stdout 打日志 → 整条协议流作废。
10. 用墙钟算仿真时间 / 用未受控随机数 → 重放漂移。
11. 缺数据显示 0 → 0 会被当真实测量参与判断。
12. 把"起了"当"能用"（`started:true` 但端口没通）。

完整清单（12 类失败模式 + 分阶段反模式 + 十条"看起来对其实错"）：
`references/14-antipatterns.md`。

---

## 9 数据与可信度：别用"验证过"骗自己

| 成熟度 | 门槛 |
|---|---|
| `DRAFT` | 能跑通，出指标 |
| `TESTED` | ≥2 工况 + 守恒达标 + 双跑一致 |
| `VALIDATED` | **公开数据** + 外部可复算 + 数据集哈希可追溯 |
| `PRODUCTION` | VALIDATED + 人工 promote + 运行期观测正常 |

**没有公开数据就封顶 TESTED。** "内部数据验过"不是 VALIDATED，它是 TESTED。
每个数字还要带可信度标签：`FACT`（实测）/ `INFER`（机理推演）/ `PRIOR`（物性常数）/ `GRAY`（灰盒修正）。
同一个结论不得混用两种标签。

---

## 10 交付前必过（摘要，全表见 `references/15-checklists.md`）

```text
[ ] 变量/单位/守恒两层表齐；每条守恒有可判定残差
[ ] 领域包三层同名（探针差集为空）；拓扑 id 与求解器 nodes[] 一致
[ ] 求解器：五操作、确定性双跑、检查点等价、非法时序被拒
[ ] 门禁：S1–S6 逐条有判据；≥2 互异工况；硬门禁一票否决
[ ] 证据：metricsHash → manifest.gateEvidence → promoted.json → audit 一条线可追
[ ] 相对基准不退化（含 ~20% 容差）
[ ] 观测：帧字段齐、meas/metrics 分离、降级显式、预测带误差带
[ ] promote 由人工发起；回滚 = 指针回退不改内容
[ ] 负证据（refuted）也入库
[ ] 品牌：SimDex 命名 + simdex-logo.jpg，`scripts/check-branding.mjs` 0 违规
```

---

## 11 命名与品牌：所有系统都是 SimDex

**每个仿真 / 决策 / 计算系统，对外统一叫 SimDex**，不允许各起名字：

```text
全称  SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>
短名  SimDex · <系统名称>                       ← 页面 title / 页签 / 卡片 / 会话标题
标识  simdex-<domain-slug>                     ← URL / service id / 审计 ref / 工作台记录 id
logo  simdex-logo.jpg（181×141，6186 B，sha256 56b51037…）—— 随 templates/ 分发
```

四条纪律：

1. **只有一个落点**：系统名与 slug 写在 `contract.ts` 的 `BRAND` / `service.mjs` 的 `BRAND` 常量里，
   页面、审计、报告都从它派生。再写一遍字符串，就是下次改名漏掉的地方。
2. **拼法唯一**：`SimDex`（Sim + Dex）。`Simdex` / `SIMDEX` / `SimDex AI` / `SimDex Pro` 一律不合规。
3. **logo 不改不造**：不裁切、不拉伸、不反色、不加阴影；深色主题给白色底托；`alt="SimDex"`；
   加载失败要在界面上说"logo missing"，不许用文字 logotype 顶替。
4. **版本不进名字**：`SimDex · 锅炉系统 v2` 违规；版本进关于页与 manifest。

八个必须出现的位置（缺一即不合规）：页面 `<title>`、页头、favicon、关于页、服务标识、工作台记录、
交接包 objective 首句、报告封面/README 首行。

核对：`node scripts/check-branding.mjs <项目目录> --slug simdex-<domain> --name "<系统名称>"`。
细则与迁移七步：`references/16-naming-and-branding.md`。

---

**资源目录**：`references/`（深水区）、`templates/`（可复制骨架）、`schemas/`（可校验）、
`scripts/`（可直接跑）、`examples/`（可对照的真实产物）。

> 最后一条纪律：**任何"通过"都必须能指到一条证据；指不到，就当没通过。**
