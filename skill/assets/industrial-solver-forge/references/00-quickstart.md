# 00 · 30 分钟跑通最小闭环

> 目标：从"什么都没有"走到"有一个能跑、能判、能留证据的最小系统"，并亲手看一遍每个环节的输出。
> 这条路**故意用最笨的物理**（集总热容链），因为这一遍要验的是**契约与证据**，不是物理。
> 全部命令与输出都在本机实测过（Windows + DSH SimuForge 工作台）。

---

## 0 你需要什么

| 项 | 要求 | 检查 |
|---|---|---|
| DSH + SimuForge 模式 | 会话里能看到 `simuforge_*` 工具 | 让 Agent 调一次 `simuforge_status` |
| Node | ≥ 18（`.mjs` 求解器零依赖） | `node -v` |
| Python（可选） | 只有用 `.py` 求解器才需要，且要注意 §3 的坑 | `py -3 -V` |
| 技能目录 | `examples/boiler-demo/`（本 skill 自带） | 四件套：`domain.json` / `manifest.json` / `solver.mjs` / `gate-criteria.json` |

---

## 1 先看一个"已经对了"的形状（3 分钟）

```text
examples/boiler-demo/
├── domain.json          领域契约：3 个状态 + 5 个输出 + 5 条门禁
├── manifest.json        求解器身份证：v1 / 五操作 / 8 个指标声明
├── solver.mjs           协议实现：init/step/checkpoint/restore/finalize + 集总热容链
└── gate-criteria.json   S2/S5 判据：no_nan_inf / 守恒 / 温度上限 / 热负荷非负
```

读的顺序是 **domain → manifest → solver → criteria**，因为这就是依赖顺序：
契约定义名字，manifest 声明能力，solver 实现协议，criteria 引用名字。
反过来读（先看 solver）会让你误以为"物理是主体"——在这一层，**协议才是主体**。

---

## 2 换行与解释器：两个必踩的坑（2 分钟）

| 坑 | 现象 | 判据 |
|---|---|---|
| `.cmd` 存成 LF-only | 手工双击能跑，程序拉起 `exit 255`，报"不是内部或外部命令" | `node scripts/check-line-endings.mjs <目录>` 必须 PASS |
| Windows 上只有 `py.exe`，没有 `python.exe` | `.py` 求解器报 `SOLVER_MISSING: cannot start solver`（看起来像"求解器不存在"） | `where.exe python` 为空就中招；三选一：①`simuforge_run` 传 `command:"py"`、`commandArgs:["-3","<entry>"]` ②设 `SIMUFORGE_PYTHON=py` ③直接用 `.mjs` |

**本机实测**：`where.exe python` 为空 → 所以本 skill 的示例与模板默认给 `.mjs`。
`.py` 模板存在，但入口要显式指定解释器。

---

## 3 跑第一次 run（5 分钟）

在项目根（`.simuforge/` 所在的那一层）执行：

```text
simuforge_run {
  manifestPath: "<项目>/examples/boiler-demo/manifest.json",
  ticks: 20, dt: 1, seed: 42,
  spec: { mFuel:8, LHV:22, mFeed:60, Tfeed:105, Tamb:20, Tsat:280, rLatent:1.6,
          C1:6, C2:9, C3:30, UA12:0.21, UA23:0.15, UAloss:0.06,
          T1:1350, T2:900, T3:275 }
}
```

实测返回（文本，不是 JSON 对象）：

```text
run run-boiler-demo-001: ok；metricsHash sha256:bf9dfb7499030bacb4a1201aa39ac2234b3bd5ae5707b26d6d3e658641520301
solverRef solver:boiler-demo@0.1.0；ticks 20；dt 1
metrics {"T.furnace":1354.6393590514572,"T.convection":903.4038441073437,"T.drum":282.6901816515483,
         "热负荷":96,"燃料热功率":176,"能量残差":3.1451229360849235e-15,"最大温度":1354.6393590514572,"子步数":20}
```

**这一刻你已经拿到了三样东西**：一个 `runId`、一个 `metricsHash`、一组带单位含义的指标。
后面所有结论都要指回这三样，否则不算结论。

### 3.1 立刻验确定性（不要等到最后）

```powershell
node scripts/verify-determinism.mjs --solver examples/boiler-demo/solver.mjs --spec spec.json --ticks 20
```

实测：

```text
PASS replay        20 ticks, byte-identical metrics
PASS resume        checkpoint at tick 10 resumes to the same trajectory
PASS discipline    step before init refused with SIMUFORGE_SPEC_INVALID
```

同一份 spec 再调一次 `simuforge_run`，`metricsHash` 必须**逐字相同**（实测两次都是 `sha256:bf9dfb74…`）。
不同就说明求解器读了 spec/seed/dt 之外的东西——通常是墙钟、环境变量或未受控随机数。

---

## 4 跑矩阵：单工况不算证据（5 分钟）

```text
simuforge_batch {
  manifestPath: "<项目>/examples/boiler-demo/manifest.json",
  ticks: 20, dt: 1,
  scenarios: [
    { id:"nominal",    spec:{…设计工况…} },
    { id:"low-load",   spec:{…mFuel 4.8, mFeed 36…} },
    { id:"coal-shift", spec:{…LHV 19.8…} }
  ]
}
```

实测：

```text
批量完成：{"total":3,"ok":3,"failed":0,"skipped":0}；耗时 240ms
- cell 0 [nominal]:    ok run=batch-mx2qzl93-00
- cell 1 [low-load]:   ok run=batch-mx2qzl93-01
- cell 2 [coal-shift]: ok run=batch-mx2qzl93-02
```

`simuforge_compare` 看差异（实测）：

```text
metric    | batch-…-00 | batch-…-01 | batch-…-02
T.furnace | 1.3546e+3  | 1.0887e+3  | 1.3138e+3
热负荷     | 9.6000e+1  | 5.7600e+1  | 9.6000e+1
燃料热功率  | 1.7600e+2  | 1.0560e+2  | 1.5840e+2
能量残差   | 3.1451e-15 | 1.0778e-14 | 7.7985e-14
```

**三个工况的响应互不相同**（热功率 176/105.6/158.4 正好对应 LHV×mFuel），这才叫"互异工况"。

---

## 5 判门禁：结论只是提案（5 分钟）

```text
simuforge_gate {
  stage: "S5",
  runId: "run-boiler-demo-001",
  criteria: [
    { id:"no_nan_inf",       check:"no_nan_inf", required:true },
    { id:"energy_conserved", check:"conservation_residual", metric:"能量残差", op:"<=", value:0.02, required:true },
    { id:"furnace_limit",    metric:"最大温度", op:"<=", value:1650, required:true },
    { id:"duty_positive",    metric:"热负荷",   op:">=", value:0,    required:true },
    { id:"drum_advisory",    metric:"T.drum",   op:"<=", value:330,  required:false }
  ]
}
```

实测：

```text
门禁 S5: PASS（pass=true）
runId run-boiler-demo-001；metricsHash sha256:bf9dfb7499…
已通过 5 项：no_nan_inf, energy_conserved, furnace_limit, duty_positive, drum_advisory
```

三条纪律，现在就记住：

1. **判据只能引用 run**，不能把 `0.019` 这种数字直接喂进来（传了会被拒）。
2. **`required:false`** 的判据不达标只进 `advisory`，不会 FAIL——建议项与硬门禁要分清。
3. **门禁不落盘**。要把 `metricsHash` 写进候选 manifest 的 `gateEvidence.hash`，否则 promote 必被拒。

---

## 6 三层同名探针（2 分钟）

```powershell
node scripts/probe-metrics.mjs --domain examples/boiler-demo/domain.json `
     --run <项目>/.simuforge/runs/run-boiler-demo-001 --manifest examples/boiler-demo/manifest.json
```

实测 PASS。它会同时打一张对照表（域声明 / 求解器上报 / 门禁引用 / 值），
**任何一列错位都会 FAIL** ——这是最便宜、最该进 CI 的一条断言。

再造一次错试试（把 `domain.json` 里 `能量残差` 改成 `energyResidual`），你会看到：

```text
declared but never reported: "energyResidual" — a required gate on it will read "not measured"
reported but never declared: "能量残差" — nothing can gate it, and the unit is unknown
```

这就是"门禁静默通过"的真身：改一个字符，守恒门禁从此不再运行，而系统看起来一切正常。

---

## 7 从示例走到自己的领域（8 分钟）

```powershell
node scripts/scaffold.mjs --id my-domain --name "我的领域" --out ./my-domain --nodes a,b,c
```

生成五个文件（domain / manifest / criteria / solver / README），其中求解器**故意是傻的**：
它只做一次弛豫，但协议、子步、守恒记账、有限性、错误码、确定性全都在。

顺序（不要颠倒）：

```text
① 改 domain.json 的变量与门禁     → probe-metrics 通过
② 登记 draft 版本                 → simuforge_solver_register
③ 跑 run 拿 metricsHash           → verify-determinism 通过
④ 再替换 solver.mjs 的 advance()/metrics() 为真物理
⑤ batch 跑 ≥2 工况 → gate S2/S5   → 记录 metricsHash
```

**为什么先傻后真**：契约错和物理错会同时表现为"指标不对"。先傻跑通，等于把两个变量分离成一次只调一个。

---

## 8 你现在拥有的东西（核对清单）

- [ ] 一个能跑的求解器（`solver.mjs`），五操作齐全、非法时序被拒
- [ ] 确定性证明（双跑同哈希 + 检查点等价）
- [ ] 三个互异工况的 run 与指标对照
- [ ] 一个 PASS 的门禁结论 + 它的 `metricsHash`
- [ ] 三层同名探针 PASS 的输出
- [ ] 一份知道"下一步该改哪里"的 README

**还没有的**（正常，这是第二阶段的事）：真物理、公开数据、VALIDATED 成熟度、
人工 promote 后的 `stable/` 版本、观测界面与迭代闭环。

接着读：`references/02-solver-rd-workflow.md`（阶段全图）→ `references/03-small-data-first-principles.md`（真物理怎么建）。

---

## 9 常见卡点速查

| 现象 | 先看哪 |
|---|---|
| `SOLVER_MISSING: cannot start solver` | 解释器不在 PATH（§2）；或 `entry` 路径相对 manifest 目录解析不到 |
| `SPEC_INVALID: init requires solverRef` | `simuforge_run` 的 manifest 缺 `solverRef`/`name+version` |
| `SPEC_INVALID: step before init` | 正常——这是被拒绝的样子，不是 bug |
| 门禁"通过"但什么都没查 | 指标名拼错（§6）；或判据 `required:false` |
| `gate_evidence_mismatch`（promote 时） | manifest 里的 `gateEvidence.hash` 不是这次 run 的 `metricsHash` |
| 两次 run 的 `metricsHash` 不同 | 读了墙钟/环境/未受控随机；用 `verify-determinism.mjs` 定位到 replay 还是 resume |
| `SIMUFORGE_QUOTA` | batch cell 数或 artifacts 体积超限；收窄矩阵或清旧产物 |
| 批量里某个 cell 失败 | 不会拖垮整批：按 `cell i` 单独看是哪个 spec 不合法 |
