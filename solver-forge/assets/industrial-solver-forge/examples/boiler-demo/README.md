# SimDex · 锅炉燃烧决策支持（示例）

> 生产系统的对象名：`SimDex：Simulation & Intelligent Model-based Decision EXecution · 锅炉燃烧决策支持系统`
> 归口标识：`simdex-boiler` · logo：`simdex-logo.jpg`（见 `references/16-naming-and-branding.md`）

这个目录是**最小可跑闭环**的实物，不是教程。四件套的依赖顺序是固定的：

```text
domain.json        契约：3 个状态 + 5 个输出 + 5 条门禁（变量名是唯一真相）
  → manifest.json  身份证：v1 / 五操作 / 8 个指标声明
    → solver.mjs   协议实现 + 集总热容链（furnace → convection → drum）
      → gate-criteria.json  S2/S5 判据（引用上面的名字，一个新名字都不造）
```

## 它已经验证过什么

| 事实 | 证据 |
|---|---|
| 讲得通 stdio-json-lines v1 | `node ../../selftest/run-tests.mjs` 的 E 段（真实起子进程） |
| 同参两跑逐位一致 | 实测 `metricsHash sha256:bf9dfb7499030bacb4a1201aa39ac2234b3bd5ae5707b26d6d3e658641520301` |
| 检查点续跑等价 | `scripts/verify-determinism.mjs` 的 resume 段 |
| 守恒到机器精度 | `能量残差 3.145e-15`（阈值 0.02） |
| 能过门禁 | `simuforge_gate` stage=S5 → PASS，5/5 判据 |
| 三层同名 | `scripts/probe-metrics.mjs` → PASS |

## 怎么跑

```powershell
# 1) 只验协议与确定性（不需要工作台）
node ../../scripts/verify-determinism.mjs --solver solver.mjs --ticks 10

# 2) 过工作台（在项目根，.simuforge/ 所在层）
#    simuforge_run  { manifestPath: ".../boiler-demo/manifest.json", ticks: 20, dt: 1, seed: 42, spec: {...} }
#    simuforge_gate { stage: "S5", runId: "<上一步的 runId>", criteria: <gate-criteria.json> }

# 3) 换到你的领域
node ../../scripts/scaffold.mjs --id my-domain --name "我的系统" --out ./my-domain
```

## 物理是什么（有意从简）

```text
C1 dT1/dt = mFuel·LHV − UA12(T1−T2) − UAloss(T1−Tamb)
C2 dT2/dt = UA12(T1−T2) − UA23(T2−T3)
C3 dT3/dt = UA23(T2−T3) − Q_steam,   Q_steam = mFeed·rLatent  if T3 ≥ max(Tsat, Tfeed) else 0
能量残差   = |Σ(Q_fuel−Q_steam−Q_loss)h − Σ C_i ΔT_i| / max(|Σ…|, ε)
```

三节点集总、显式欧拉、5% 子步规则。**这不是要证明的模型**——它要证明的是：契约、协议、守恒记账、门禁、证据链这五件事能在 200 行里同时成立。

真实项目的物理起点见 `references/03-small-data-first-principles.md`；案例里那套 15 个候选版本的做法见 `references/13-case-boiler.md`。

## 不要照抄的部分

参数（`UA12 / UA23 / C1..C3 / rLatent`）、阈值（1650 ℃ / 0.02）、系统名——全是**示例值**。
换领域时它们必须重定，并且只允许出现在 `domain.json` 与 `spec` 里，不许散进代码。
