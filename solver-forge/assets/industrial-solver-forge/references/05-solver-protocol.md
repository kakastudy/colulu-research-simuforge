# 05 · 求解器协议与 manifest：让引擎"可治理"

> 求解器的验收标准不是"算得对"，而是**可确定性重放、可中途暂停、可被外部计时计量**。
> 算错可以改；重放不一致，证据链就永远对不上。

---

## 1 五个操作，别发明第六个

```text
init(spec, solverRef)   初始化：工况、初值、参数、随机种子
step(t, dt) → frame     推进一个时间步，返回该步指标
checkpoint() → state    导出可复现续跑点
restore(state)          从续跑点继续（结果必须与不间断运行逐位一致）
finalize()              收尾、产出该次运行的指标与哈希
```

**为什么是这五个**：`init` 定初值、`step` 是唯一可被打断的推进单元、`checkpoint/restore` 让长任务可续、
`finalize` 让"这次运行的结果"有明确边界。加第六个操作，宿主的四态状态机就得改写。

---

## 2 线格式（stdio-json-lines v1）

一行一个 JSON 对象。**stdout 只放帧，日志一律走 stderr。**

```jsonc
// host → solver
{ "v": "v1", "id": 1, "op": "init", "payload": { "spec": {...}, "solverRef": "solver:boiler@0.3.0", "seed": 42 } }

// solver → host（成功）
{ "v": "v1", "id": 1, "ok": true, "payload": { "solverRef": "...", "dt": 1.0, "nodes": ["furnace","convection","drum"], "metrics": ["..."] } }

// solver → host（失败）
{ "v": "v1", "id": 2, "ok": false, "error": { "code": "SIMUFORGE_SPEC_INVALID", "message": "step before init" } }
```

| 规则 | 内容 | 违反后果 |
|---|---|---|
| `v` | 恒为 `"v1"` | 宿主映射成 `SOLVER_MISSING` 并停流 |
| `id` | 宿主单调递增的正整数，**没有 seq** | 答错号 = 答给了别的调用（宿主只记 unsolicited） |
| stdout | 只能有协议帧 | 出现一行非 JSON → 整条流判损坏、全部 pending 一起失败（**这是故意的**：id 对号已不可信） |
| stderr | 人类日志，原样转 console | 往 stdout 打日志 = 让整条流作废 |
| 单帧上限 | 默认 1 MiB | 超限 `SIMUFORGE_QUOTA` 并停流 |

**实现纪律**：读一行 → `JSON.parse` → 校验 `v` → 分发 `op` → 写回。不要用任何缓冲库替代按行读，
不要给 stdout 设编码（会绕过帧长与 UTF-8 处理）。

---

## 3 每个操作的请求/响应契约

| op | 请求必填 | 允许出现 | 典型响应 payload |
|---|---|---|---|
| `init` | `spec`, `solverRef` | `network`, `seed` | `{solverRef, dt, nodes[], metrics[], networkSource}` |
| `step` | `t`（数值） | `dt` | `{t, metrics:{...}}` |
| `checkpoint` | —— | —— | `{checkpoint:{...}}` |
| `restore` | `checkpoint` | —— | `{t}` |
| `finalize` | —— | —— | `{steps, simulatedSec, metrics}` |

### 3.1 `networkSource` 的含义（容易忽略但很关键）

`init` 回执里的 `networkSource ∈ {supplied, default}`：

- `supplied`：用的是调用方传进来的 plant/network；
- `default`：传进来的东西不可用或没传，退回了内置网络。

**纪律**：`default` 时**不得**在 manifest 或报告里记 `plantRef`——那会把"我用了默认参数"伪装成"我用了这台设备"。

### 3.2 浮点与时间

- `t` 由宿主按 `t = tick × dt` 计算，**求解器不得读墙钟**；读墙钟 = 重放必漂移。
- 种子由 `init` 的 `seed` 给出；内部任何随机数必须来自该种子。
- 同参两次运行必须**逐位一致**（包括 `metrics` 的浮点尾数）。

---

## 4 错误码：封闭词表，不许自创

| 码 | 什么时候用 |
|---|---|
| `SIMUFORGE_SPEC_INVALID` | spec/payload 结构错、未知 op、非 JSON、时序错（step before init） |
| `SIMUFORGE_DOMAIN_MISMATCH` | spec 与该领域契约不匹配 |
| `SIMUFORGE_SOLVER_MISSING` | 求解器不存在/起不来/流断了/版本不符 |
| `SIMUFORGE_GATE_FAILED` | 门禁判定未通过（由宿主侧产生） |
| `SIMUFORGE_IMMUTABLE` | 试图改不可变对象（同名版本、stable） |
| `SIMUFORGE_DENIED_AUTO` | 自动化试图做人才能做的事（promote） |
| `SIMUFORGE_QUOTA` | 超配额/超帧长/超预算 |
| `SIMUFORGE_NUMERIC` | 数值失败（NaN/Inf/发散） |
| `SIMUFORGE_BUSY` | 状态不允许（重复 start、单请求超时） |

**反模式**：`error.code = "INTERNAL_ERROR"` / 只给 `message` 不给 `code` / 用 HTTP 状态码当协议码。

---

## 5 时序违规的正确反应

| 违规 | 正确做法 | 错误做法 |
|---|---|---|
| `init` 之前 `step` | 回 `SPEC_INVALID: step before init` | 自动补一个默认 init（会把"没配置"变成"用默认值"） |
| `step` 的 `t` 不是数值 | 回 `SPEC_INVALID` | 用内部计数器兜底 |
| `step` 的 `dt ≤ 0` | 回 `SPEC_INVALID` | 取绝对值 |
| 重复 `init` | 允许覆盖**当且仅当**语义明确；否则回 `BUSY` | 悄悄重置（时间轴断裂） |
| 未知 `op` | 回 `SPEC_INVALID: unknown op: x` | 忽略并继续（调用方会等到超时） |
| `restore` 的 checkpoint 与本模型不匹配 | 回 `SPEC_INVALID`，字段级说明不匹配在哪 | 部分恢复（产生"半个状态"） |

---

## 6 子步：求解器自己的责任

协议里**没有**子步消息。宿主只发 `dt`，求解器必须自己保证单步稳定。

**5% 规则**（三个内置参考求解器都用它）：先算该模型最快的松弛时间 `τ_min`，单子步不超过 `0.05 × τ_min`。

| 模型 | `τ_min` 的算法 |
|---|---|
| 集中热容网络 | `min(C_i / Σ_j UA_ij)` |
| 反应釜 | `min(1/k, τ_cool)` |
| 水箱 | 液位变化达上限 5% 所需时间 |
| 电池 RC | `min(R_i C_i)` |
| 显式对流（PDE） | CFL：`0.5 × Δx / u` |

子步数 `n = ceil(dt / ceiling)`，每子步 `dt/n`。**报告里要写本次实际用了几个子步**（进 `metrics` 或 `meta`），
否则"结果对不上"时无法判断是物理变了还是数值变了。

---

## 7 检查点与恢复

| 项 | 要求 |
|---|---|
| 内容 | 完整可续跑状态：状态向量、时间、步数、随机数状态、solverRef、seed |
| 良态判定 | 只接受 `metrics` 全限的检查点；含 NaN 的那份记 fault，**永不**作为恢复点 |
| 恢复一致性 | `restore → step×N` 必须与"不间断运行 step×N"逐位一致 |
| 恢复后的状态 | 只能进 `paused`，不能直接 `running`（人要看一眼） |
| 保留 | 环形保留最近 8 份，落 `runs/<runId>/checkpoint/last-good.json` |

**验收**：`scripts/verify-determinism.mjs` 的 `resume` 段跑两条路径（一次跑完 vs 跑一半停再续），比对最终 metrics。

---

## 8 manifest（v1）：求解器的身份证

```jsonc
{
  "schemaVersion": 1,
  "name": "boiler",                          // kebab-case，同时是目录名
  "version": "0.3.0",
  "solverRef": "solver:boiler@0.3.0",        // 或由 name+version 推导
  "protocol": "stdio-json-lines",
  "protocolVersion": "v1",
  "entry": "solver/run.py",
  "runtime": { "command": "python", "args": [] },
  "determinism": { "seed": 42, "floatMode": "strict" },
  "deps": { "python": "3.11" },
  "ops": ["init", "step", "checkpoint", "restore", "finalize"],
  "deterministic": true,
  "metrics": [
    { "name": "T.furnace", "unit": "degC", "direction": "target" },
    { "name": "能量残差",   "unit": "1",    "direction": "minimise" }
  ],
  "gateEvidence": { "hash": "sha256:..." }
}
```

### 8.1 校验器的三条口径（都必须满足）

| 校验器 | 管什么 |
|---|---|
| `validateSolverManifest` | `solverRef` 或 `name+version`；`protocol`；`protocolVersion` 恰为 `v1`；`version`；`entry`；`ops` 含全部五个 |
| 登记时额外 | `name` 匹配 `/^[a-z][a-z0-9-]*$/`；`version` 非空且不含 `/` `\` |
| promote 时额外 | 必须有 `schemaVersion` / `name` / `version` / `entry` 四个字段 |

### 8.2 `gateEvidence.hash` 的对齐规则

```text
manifest.gateEvidence.hash  ===  该次 gate 的 metricsHash
metricsHash 由宿主对 runs/<runId>/metrics.json 的 metrics 做 canonical + sha256 得到
```

**不允许**：调用方自己算一个哈希写进 manifest。对不上 = `gate_evidence_mismatch`，promote 被拒。

---

## 9 入口文件与解释器（Windows 上的真实坑）

宿主按 `entry` 扩展名决定启动方式：

| 扩展名 | 启动 | 注意 |
|---|---|---|
| `.mjs` / `.js` / `.cjs` | 当前 node 进程的 `execPath` | 推荐：DSH 自带 node，永远可用 |
| `.py` | `process.env.SIMUFORGE_PYTHON`，缺省 **`python`**（win32）/ `python3` | **很多 Windows 机器只有 `py.exe`，没有 `python.exe`** |
| 其它 | 当可执行文件直接起 | 需要 shebang 或 `.exe` |

> **本机实测**：这条机器 `where python` 为空，只有 `C:\Windows\py.exe`。用 `.py` 入口时必须三选一：
> ①`simuforge_run` 传 `command:"py", commandArgs:["-3","<entry>"]`；②设环境变量 `SIMUFORGE_PYTHON=py`；
> ③直接用 `.mjs` 入口。
> **否则报错是 `SOLVER_MISSING: cannot start solver`，看起来像"求解器不存在"，实际是解释器不在 PATH** —— 这是最容易误判的故障。

其余启动事实：子进程带 `windowsHide: true`（否则每起一台求解器桌面闪一个黑窗）；
启动超时 10 s；单请求超时 30 s；单步墙钟 2 s；整次 run 默认预算 10 min（可 `budgetMs` 覆盖）。

---

## 10 确定性：怎么证明，而不是怎么声明

### 10.1 三条硬要求

1. 不读墙钟、不读环境变量、不读外部文件（除 `init` 时给的 spec）。
2. 随机数只来自 `seed`；遍历顺序固定（不要用无序 Map/Set 的迭代顺序参与计算）。
3. 浮点模式的求和顺序固定（并行归约要固定分块）。

### 10.2 验收

```text
runAsolver(scenario, seed) → metricsA
runAsolver(scenario, seed) → metricsB
assert canonicalHash(metricsA) === canonicalHash(metricsB)
```

脚本：`scripts/verify-determinism.mjs`。**只声明 `deterministic:true` 不算**。

### 10.3 检查点等价性（第二条确定性）

```text
A: init → step×20 → metricsA
B: init → step×10 → checkpoint → restore → step×10 → metricsB
assert metricsA === metricsB
```

---

## 11 求解器骨架（三份，按需选）

| 模板 | 适用 | 依赖 |
|---|---|---|
| `templates/solver.mjs` | **默认推荐**：node 直跑，零依赖 | 无 |
| `templates/solver.py` | 团队用 Python；只用 stdlib | 无（可选 numpy） |
| `templates/solver-lib.md` | 想接 SciPy/CasADi 时怎么替换数值内核 | 见 `03` §4 选型表 |

三份骨架都实现：五操作、子步、守恒残差上报、有限性自检、错误码、确定性。
**它们不实现物理**——物理是你的事；它们只保证"协议这层不出错"。

---

## 12 反模式（这一篇专属）

1. 🚫 往 stdout 打日志。
2. 🚫 用 `Date.now()` 算 `t`。
3. 🚫 单步不设上限，"信一次大步长"。
4. 🚫 `init` 没给 spec 就用默认值静默兜底（`networkSource` 已经被设计成显式）。
5. 🚫 自创错误码。
6. 🚫 检查点只存部分状态（恢复后轨迹漂移）。
7. 🚫 只在 manifest 里声明 `deterministic:true` 而不做双跑验证。
8. 🚫 守恒残差只在 `finalize` 算一次。

---

## 13 一页验收卡

```text
[ ] 五操作齐全，未知 op 被拒
[ ] 非法时序（step before init）返回 SPEC_INVALID，不崩
[ ] 双跑逐位一致（metricsHash 相同）
[ ] checkpoint/restore 与不间断运行等价
[ ] stdout 只有帧；stderr 有日志
[ ] 单帧 < 1 MiB；单请求 < 30 s；单步 < 2 s
[ ] 每帧 metrics 全有限；守恒残差每帧上报
[ ] 子步数可见（写在 metrics 或 meta）
[ ] manifest 过三条校验口径；name 是 kebab-case
[ ] 入口能被正确解释器拉起（Windows 上确认 python/py）
```
