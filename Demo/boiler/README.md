# Demo · 锅炉燃烧决策支持系统

> **SimDex：Simulation & Intelligent Model-based Decision EXecution · 锅炉燃烧决策支持系统**
> 归口标识 `simdex-boiler` · logo `simdex-logo.jpg`

300 MW 级燃煤机组的**炉膛燃烧反应器求解器**（stdio-json-lines v1，15 个候选版本 / 2 个稳定版本）
＋架在其上的**决策支持系统**：逐帧重放 → 规则求值 → SSE 看板 → **版本自迭代**。
每个结论都能反查到 `runId` 与指标哈希。

本目录是这套系统的**成果展示与证据索引**；方法论侧（协议、门禁、迭代）见
[`../../skill/assets/industrial-solver-forge/references/13-case-boiler.md`](../../skill/assets/industrial-solver-forge/references/13-case-boiler.md)。

## 目录

```
infographic.html        成果长图（1440×6529，含自迭代全流程与自动截图）—— HTML 源，可编辑
infographic.png         发布件（2880×13059，4.2 MB）
screenshots/            工程自带验收脚本自动抓取的原始截图（见下表）
simdex-logo.jpg         品牌素材（181×141，6,186 B，sha256 56b51037…）
```

## 关键数字

| 项 | 值 | 出处 |
|---|---|---|
| 候选 / 稳定版本 | 15 / 2（0.1.0 → 0.15.0；stable 0.2.0、0.3.0） | `.simuforge/{candidate,stable}/boiler-reactor/` |
| 帧内指标 | 89 项（含 11 通道噪声尺度 κ、RMSE/MAE、降级计数、30/60 min 预测） | 决策服务帧结构 |
| 数据 | 50,091 行 × 55 列，2022 全年，10 min 采样 | `锅炉燃烧反应器求解器方案.md` |
| 守恒残差 | 质量 1.33e-16（阈值 1e-9）· 能量 3.85e-16（阈值 1e-6） | `runs/batch-mwwv9pb8-00/metrics.json` |
| 精度演进 | 主蒸汽流量 RMSE 5.64 → **3.09** t/h；排烟温度 1.451 → **1.025** K | `验证报告-boiler-reactor-0.1.0.md`、`验证报告-0.2.0-下一阶段.md` |
| 场景落点 | 6 场景 6/6 命中（drum / furnace / superheater / stack ×2 / drum） | `verify_hotspots.mjs` |
| 决策规则 | 11 条（10 建议 + 1 需确认，**无自动**） | `controls/candidate/boiler-health-decision/1.0.0/plan.json` |
| 回测 | 误报 0 / 漏报 0（干净窗口 + 唯一归因） | `backtest_report.json` |

## 证据链（可核对）

```text
run        .simuforge/runs/batch-mwvkix17-00/        manifest + metrics + log
metrics    metricsHash = sha256:513ba8a0…219d42
gate       S6 PASS（gateEvidence{stage:S6, runId, hash, metricsHash, datasetId, splitId, batchId}）
promote    stable/boiler-reactor/0.3.0/promoted.json → {gateRun, gateHash, note} + 审计行 actor:"user"
```

八级判据：S1 数据质量 · S3 十项精度 · S4 三个月留出整周（各 1008 步）· S5 守恒 + 故障检出（tms/CO₂）+ 沾污 + 30/60 min 预测 · S6 哈希对齐。
自迭代复核 **13 项 = 7 精度 + 6 项"相对基准不退化"**。

## 自迭代（本案例的重点）

七步闭环：采样窗口 → 生成建议 → 校验与限幅（白名单 10 参数 → 类型 → **±8%**）→ 新版本落盘（复制而非原地改）
→ 改后复测 → **13 项门禁** → 交接待批（**promote 只能人工**）。

三种执行体共用一份目标包：本地 worker（秒级确定性）· headless 会话（无人值守）· 客户端会话（人机协同）。
能力缺失（CLI 不在、桥不可用）如实显示，不给"大概能跑"。

### 截图（工程自带 `verify_*.mjs` 自动抓取的原件）

| 文件 | 原文件名 | 内容 |
|---|---|---|
| `screenshots/iterate.png` | `ui-09-engine-iterate.png` | 迭代控制台：基准版本 / 采样窗口 / 策略 / 执行体 / 门禁复核 |
| `screenshots/iterate-v2.png` | `ui-22-iterate-ui-v2.png` | 迭代界面 v2：事件按角色着色，结果区逐条 PASS/FAIL，参数 from→to 带理由 |
| `screenshots/substrate.png` | `ui-23-substrate-pick.png` | 执行体选择：本地 worker / headless / 客户端会话 |
| `screenshots/goal-session.png` | `ui-18-goal-session-ui.png` | Goal 会话：objective / 现状 / 硬约束 / 完成判据 四段式交接 |
| `screenshots/acceptance.png` | `ui-16-iteration-acceptance.png` | 迭代验收：状态条 → 参数改动 → 门禁逐条 → 落盘追溯 |
| `screenshots/versions.png` | `ui-08-engine-versions.png` | 版本管理：每个版本显示门禁结论 + runId + 哈希，只增不改 |
| `screenshots/prod.png` | `ui-19-prod-running.png` | 生产运行：逐帧回放 + 告警 + 决策，模型值与实测值分字段 |
| `screenshots/cfd.png` | `ui-04-cfd-heatmap.png` | 昂贵过程量：CFD 异步重算 + 节流 + `stale` 标记 |
| `screenshots/verification-overview.png` | `验证结果可视化.png` | 验证总览 6 面板：RMSE 对照 / 门禁矩阵 / 三条时序 / 故障检出时间线 |
| `screenshots/verification-health.png` | `验证结果可视化-3健康守恒预测排放.png` | 健康 / 守恒 / 预测 / 排放四类指标 |
| `screenshots/principle.png` | `ui-07-engine-principle.png` | 引擎原理图（方程与状态如何在界面上被解释） |

## 诚实边界（不隐藏的部分）

| 项 | 结论 |
|---|---|
| 5 项未达初始阈值 | 主汽压力 0.119 vs ≤0.06、CO 98.4 vs ≤60、CO₂ 684 vs ≤500、SO₂ 23.6 vs ≤15、NOx 16.5 vs ≤12；用"月均值 ±0.04σ、\|ρ\|≤0.3"的噪声底/相关性地板证据修订阈值，**理由写进报告正文** |
| 排放通道 | 月均值偏离年均仅 ±0.04σ、10 min 尺度 \|ρ\|≤0.3 → 判定**数据信息极限**，任务标记"经验证阻塞" |
| 变负荷 | 合成 50%–130% 包络只证"数值稳定 + 守恒 + 物理界"，**明确不证精度** |
| 汽包时间常数 | 10 min 分辨率下不可辨识 → 取验证段最优值并在参数表注记 |
| 煤质 | 无化验单 → 门捷列夫式 + 文献区间，**只作先验与校核，不改已标定系数** |

另附 **15 张故障卡**（假成功 / 黑窗 / LF 批处理 255 / 端口写死 / 会话投递 / 产物陈旧 / 阈值过敏 …），
每张配一条可复跑断言，见方法论侧的 `13-case-boiler.md` §事故与修法。

## 这张长图怎么看

`infographic.html` 分六段：关键数字 → 工艺链条（9 契约节点 / 4 求解器逻辑节点）→ 门禁与证据（版本演进 + 证据链）
→ **自迭代**（七步 + 三种执行体 + 三道闸 + 5 张截图）→ 过程与验证（6 面板 + 四类指标 + 版本管理 + 生产运行 + CFD）
→ 抄什么（六条跨领域结论）。

> 若平台限制图片高度，在 `infographic.html` 的 `<!-- 自迭代 -->` 与 `<!-- 过程与验证 -->` 之间切开成两张。
