# 07 · 迭代闭环与 promote：版本是治理单元

> 迭代的产物不是"更好的模型"，是 **一个新版本号 + 一份对得上的证据**。
> 版本号是治理单元：它决定谁能写、能写什么、出错时退回到哪。
> 把版本当文件夹的项目，第三次迭代就会开始"就地改一下"，然后所有历史结论同时失效。

---

## 1 三段分权：谁能写、能写什么、为什么 candidate 只能新增

| 段 | agent 权限 | user 权限 | promote 通道 | 段内允许的东西 | 写坏的代价 |
|---|---|---|---|---|---|
| `draft/<name>/<version>/` | 读/建/改/删 **全权** | 全权 | 无职分 | 草稿、探针、日志、废版本、半成品 | 零：可覆盖、可删除 |
| `candidate/<name>/<version>/` | 读 ✅ 建 ✅ **改 ❌ 删 ❌** | 全权 | 只读 | 一个**完整可跑**的版本目录 + 变更说明 | 中：多一个无人引用的目录 |
| `stable/<name>/<version>/` | **只读** | **只读** | 唯一写入口，且**只能新增** | 已过门禁、经人批准的版本 + `promoted.json` | 高：线上引用会指向它 |

**candidate 只能新增、不能修改，是为了让"被测对象"和"被批准对象"是同一个东西。**

1. **改 = 覆盖 = 证据脱钩**。跑门禁时测的是版本 A；允许就地改，人工 promote 时读到的是 A′。
   `gateEvidence.hash` 只对 `metrics` 做哈希，不对源码做哈希——所以哈希**照样对得上**，而它证明的是 A 不是 A′。
2. **同名同版本不覆盖是版本链唯一的硬结构**。一旦允许 overwrite，"0.3.0 是什么"永远没有答案，
   事故复盘只能停在"当时那个 0.3.0"。
3. **要改就发新版本号**：`0.3.0 → 0.3.1`，旧版本原样保留当对照。
   代价是多一个目录（几 MB），收益是每个结论都有 `solverRef` 可指。

> 判据（可复跑）：对已存在的 candidate 路径做第二次 create → **结构性抛错**（不是返回 deny，也不是静默覆盖）；
> 报错原文要能读出"create 变成 overwrite 是版本冲突毁掉证据的方式"。

---

## 2 四条不变式

| # | 不变式 | 判据（可复跑） | 违反后的典型症状 |
|---|---|---|---|
| **V1** | 同名同版本不覆盖 | 同路径 create 第二次 → 抛 `SIMUFORGE_IMMUTABLE` | 重跑一次迭代，旧版本内容被新内容顶掉 |
| **V2** | 目录已存在即拒绝 | 迭代入口先算目标版本号，**目录存在就 +1**（循环上限 50） | "覆盖写入"静默发生，审计里看不出 |
| **V3** | 新版本 = 完整副本 + 差异 | 新目录 = 基准目录**整份 copytree**，再应用差异；`diff` 只应出现 `params.json` / `manifest.json` | 新版本缺文件，manifest 说能跑，跑到一半 `SOLVER_MISSING` |
| **V4** | `stable` 只读，回滚 = 指针回退 | `stable` 内 modify/delete 对**所有 actor** 都 deny；回滚只写 journal + audit | 有人"顺手修一下 stable"，回滚变成改历史 |

```python
# V2 + V3：版本号先算，副本整份复制，绝不覆盖
ver = bump(base_version)                      # 0.3.0 → 0.3.1
dst = root / "candidate" / name / ver
guard = 0
while dst.exists():                           # 存在就再 +1，最多 50 次
    guard += 1
    assert guard <= 50, "版本号推进失败：连续 50 个目录已存在"
    ver = bump(ver); dst = root / "candidate" / name / ver

shutil.copytree(src, dst)                     # 不用 dirs_exist_ok：它会把 V2 变成 overwrite
apply_changes(dst / "params.json", changes)   # 差异只落在 params / manifest.iteration
write_json(dst / "manifest.json", {**manifest, "iteration": {...}})
```

> **V3 的判据要按字节核**：迭代后用"旧版 `params.json` 的字节 + mtime 双一致"作为用例，
> 证明副本里没被误改（案例做法，见 `决策支持系统-研发与验收报告.md:123`）。

---

## 3 引用形式 `solver:<name>@<version>`

```text
solver:<name>@<version>        例：solver:boiler-reactor@0.3.0
control:<name>@<version>       例：control:boiler-health-decision@1.0.0
```

| 用引用 | 用路径 | 差别 |
|---|---|---|
| `solver:heatex@3` | `.simuforge/stable/heatex/3/solver/run.py` | 前者跟着治理单元走，后者跟着磁盘走 |
| 工作区迁移/重装/换盘后仍可解析 | 换盘即失效 | 路径不是身份 |
| 两条不同证据能指向同一身份 | 两条证据可能指向同一路径的不同时刻 | 引用可判等，路径不可 |

**结论必须指向引用，不能指向路径**，原因有三条：

1. **路径会漂**：项目根换一次，历史报告里的路径全废，而引用仍然可解析。
2. **路径无版本语义**：`candidate/x/0.3.0/` 和 `stable/x/0.3.0/` 是两个目录、一个身份；
   写成路径就无法表达"这两个是同一个版本"。
3. **manifest 推导规则**：`manifest.solverRef` 优先，否则回落到 `solver:${name}@${version}`。
   两者都没有的 manifest **无法登记**——"我是谁"必须有答案。

判据：任取一份报告里的"通过"结论，`grep` 它引用的 `solverRef`；
用该引用去解析路径 → 必须命中；解析不到 = 结论作废（不是"文档过时"）。

```js
// 引用解析：先认 stable，再认 candidate（candidate 只用于"待批准"的引用）
function resolveRef(ref) {                      // "solver:boiler@0.3.0"
  const m = /^solver:([a-z][a-z0-9-]*)@(.+)$/.exec(ref);
  if (!m) throw new Error(`不是 solver 引用：${ref}`);
  const [, name, ver] = m;
  for (const zone of ['stable', 'candidate']) {
    const dir = join(root, zone, name, ver);
    if (existsSync(join(dir, 'manifest.json'))) return dir;
  }
  throw new Error(`引用无法解析：${ref}（stable/candidate 都没有这个版本）`);
}
```

**引用与路径的混用是最常见的口径污染**：报告里写引用、日志里写路径、UI 上显示版本号，
三处一旦不同步，复盘时没人能确定"当时到底是哪一版"。统一成引用，其余都是它的投影。

---

## 4 迭代七步闭环

```text
采样窗口 → 生成建议 → 校验与限幅 → 新版本落盘 → 改后复测 → 门禁判定 → 交接待批准
```

| 步 | 动作 | 产物 | 失败时怎么办 |
|---|---|---|---|
| **1 采样窗口** | 从帧环形缓冲/历史取一个窗口（案例默认 300 帧 ≈ 50 h，`windowSummary()` 出统计） | 窗口描述：起点行号、步数、有效步数、指标均值/σ | 窗口为空 → **直接失败**，报"没有可采样的窗口"，不发新版本 |
| **2 生成建议** | 数据驱动再标定 和/或 LLM 建议（`strategy ∈ {data-driven, llm, both}`） | 变更清单 `changes[]`：`{param, value, reason}` | 调用失败/解析失败 → **自动退回数据驱动**，日志写 reason，不是静默吞 |
| **3 校验与限幅** | 白名单参数 + 必须数值 + `clamp(cur×0.92, cur×1.08)` | 过滤后的 changes + **丢弃清单** | 非白名单/非数值 → 丢弃并记账；丢弃清单为空才允许记为"有变更" |
| **4 新版本落盘** | copytree 基准目录 → 应用 changes → 写 `manifest.iteration{from,at,strategy,changes,id}` | `candidate/<name>/<ver>/` | 目录已存在 → 版本号 +1 重试（上限 50），**不许覆盖** |
| **5 改后复测** | 在**新版本**上 run/batch，**≥2 个互异工况** | `runId` + `metricsHash` × k | 只跑 1 个工况 → 结论封顶 `TESTED`，不许出 VALIDATED 级结论 |
| **6 门禁判定** | S1–S6 判据（含"相对基准不退化"），把 `metricsHash` 回写 `manifest.gateEvidence.hash` | gate 结果 + 落盘的 gateEvidence | FAIL → `needs-review`：候选**保留**、不得用于生产；不许改阈值重判 |
| **7 交接待批准** | 生成交接包 + 变更说明 + 提名 | `goals/<goalId>.{json,md}`、变更说明、复跑脚本 | 投递断言不满足 → `delivered-degraded` + 明说降级原因（见 §7） |

```js
// 七步里最容易被绕过的一条顺序断言：版本目录必须在"改"之前判定不存在
assert(!existsSync(dst), `版本已存在：${dst}`);   // 放在 copytree 之前，不是之后
```

> 三条纪律：**步骤可以并发，顺序不能倒**（先建版本再改文件）；**每步都要有产物**（没有产物的步等于没做）；
> **失败要能停在原地**（候选保留 + 原因可读，不是把磁盘回滚成一片空白）。

---

## 5 三种执行体与"人"

| 执行体 | 是什么 | 适合 | 代价 |
|---|---|---|---|
| **本地 worker** | 服务内部直接跑（案例 `iterate_worker.py`）：copytree + 再标定 + 复核 | 无人值守的确定性再标定 | 不用模型，能力上限就是那段脚本 |
| **headless 会话** | 一次性进程 + NDJSON 事件流，交接包当 prompt | 批量矩阵、CI | 不挂 UI，预算要自己兜 |
| **客户端桥会话** | 在本机客户端新建**可见**会话 + Goal + 首轮已投递 | 要人在环、可中断、可 steer | 依赖客户端在跑；端口是**现选的** |

**三者共用同一份目标包与同一套门禁判据**——执行体可换，契约不换，这是能复用的唯一原因。
**"人"不在这个名单里，因为人不是执行体**：人不生产候选，人只做两件事——发起 promote、裁决冲突。

### 5.1 能力探测如实报告

```text
候选 1  DSH_CLI 环境变量指向的可执行文件
候选 2  PATH 上的 dsh  --version / --help   ← 实证，不猜
候选 3  asar + electron-as-node 组合（只有 Electron 壳时的退路）
```

| 结果 | 要写什么 | 不许写什么 |
|---|---|---|
| 探测到 | `{available:true, method:"<命中哪条>", version:"<--version 原文>"}` | 只写 `available:true` 不给 method |
| 探测不到 | `{available:false, reason:"<哪条路都失败，原文>"}` + 交接包已落盘 + 复制指令 | "已投递"、"稍后会自动拉起" |
| 不确定 | 当成**不支持**，走 headless | "应该可以试试" |

> 判据：拿一个**桩 CLI**（案例 `dsh_cli_stub.mjs`）验证拉起路径真实可用；
> 真机没有 CLI 时，界面必须显示 `available:false` 与 reason，而不是显示一个永远转圈的按钮。

---

## 6 Goal 交接包：三段式，可抄

```yaml
# .simuforge/goals/<goalId>.yml  —— 执行体读这一份，人审这一份
objective: >-
  在 boiler-reactor 领域下为 炉膛温度 T_f 与 主汽温度 T_ms 交付求解器 0.4.0，
  使 S3 六项精度判据与 S5 守恒判据在 ≥2 个互异工况上 pass，且 falsePositive = 0。

context:
  baseVersion: solver:boiler-reactor@0.3.0        # 从哪个版本出发
  newVersion: 0.4.0                               # 目标版本号（必须不存在）
  window: { startRow: 8496, steps: 1008, validSteps: 1005 }
  windowRmse: { ms: 5.94, tms: 0.559, tfg: 1.48 } # 采样窗口的现状，不是愿望
  appliedChanges:                                 # 已确定要应用的（可空）
    - { param: tau_drum, value: 7200, reason: "验证段 RMSE 最优" }
  llmNote: null                                   # 没调模型就写 null，不要省略这个键

constraints:                                      # 硬约束，写进 prompt，别指望自觉
  - 只允许写 draft/ 与 candidate/；stable/ 只读
  - 禁止修改领域包的单位、量纲与守恒阈值
  - 禁止调高任何硬门禁阈值以通过判定
  - 自检必须 ≥2 个互异工况，单工况不得下结论
  - gateEvidence.hash 必须等于该次 gate.metricsHash
  - promote 只能由人工会话发起；Agent 不得自称已 promote，不得伪造 actor

acceptance:                                       # 判据名必须与领域包同名（三层同名）
  - stage: S3
    criteria:
      - { id: rmse_tms, metric: RMSE_主汽温度, op: "<=", value: 2,   required: true }
      - { id: rmse_tfg, metric: RMSE_排烟温度, op: "<=", value: 2,   required: true }
  - stage: S4
    criteria:
      - { id: rmse_holdout, metric: RMSE_主汽温度_留出, op: "<=", value: 2, required: true }
  - stage: S5
    criteria:
      - { id: mass_conserved, check: conservation_residual, metric: 质量残差, op: "<=", value: 1e-9, required: true }
      - { id: energy_conserved, check: conservation_residual, metric: 能量残差, op: "<=", value: 1e-6, required: true }
  - stage: S6
    criteria:
      - { id: evidence_aligned, check: no_nan_inf, required: true }   # 哈希对齐由脚本查，见 references/06-gates-and-evidence.md
  - deliverable: candidate/boiler-reactor/0.4.0/ 含 manifest.json + 变更说明 + 复跑脚本
```

### 6.1 必须写清的五件事

1. **objective 可判定且带数量**：`≥2 个工况`、`falsePositive = 0`。写成"提升精度"就无法验收。
2. **禁止清单**：改领域单位/量纲、调守恒或热力学阈值、直接写 `stable/`、伪造 `actor`。
3. **交付物路径**：候选区目录 + `manifest.json` + 变更说明 + 复跑脚本，四件缺一不算交付。
4. **门禁判据与领域包同名**：`metric` 名必须能在 `domain.json` 的变量表里查到（三层同名，见 `references/04-domain-contract.md`）。
5. **"promote 只能人工"**：写进 constraints，**并且**在工具面不提供通道（写了但不隔离 = 没写）。

> 判据：交接包渲染成 markdown 后必须含四段——`## objective` / `## 现状` / `## 约束（硬）` / `## 完成判据`；
> 缺任一段的包视为不合格，不许投递。

### 6.2 一句话 goal 句式（可直接抄进会话）

```text
在 <domain> 下为 <变量/位置> 交付一个求解器 <新版本号>，使 gate 在 <k≥2> 个工况上 pass，
且 falsePositive = 0；只写 candidate/，promote 只能人工发起。
```

这句话同时锁住了四件事：**在哪个领域**（不改单位）、**交付什么**（版本号而非"改进"）、
**怎么算过**（k 个工况 + 误报为零）、**权限边界**（不许自己晋级）。少任何一段，执行体都会自由发挥。

**goal 句式与交接包的关系**：句式是"人能一眼看懂的那一行"，交接包是可被程序读取的全量。
两者必须一致——句式里的版本号与 `context.newVersion` 不同，就是两份互相矛盾的指令。

---

## 7 投递的四条必查断言 + 完成判定

`200` 回体里有 `ok / sessionId / requestId / goalId / attached / goalMode / accepted`。
**看到 `ok:true` 就收工，是"假成功"在迭代链上的同一副面孔。**

```js
assert(res.sessionId)              // ① 会话建了
assert(res.goalId)                 // ② goal 建了（null = 只是普通会话，没有 goal-round driver）
assert(res.goalMode === true)      // ③ 桥自己承认是 goal 模式
assert(res.attached !== false)     // ④ false = 没挂进工作区（用户看不见）；null = 无法确认，必须告警
```

任一不满足 → 迭代状态记 **`delivered-degraded`**，并在 UI 明说降级原因。
**绝不许**把它当"已投递成功"。

### 7.1 完成判定靠产物与门禁，不轮询会话

| # | 判据 | 怎么查 |
|---|---|---|
| 1 | 产物出现 | 候选区多了新版本目录：`candidate/<name>/<ver>/manifest.json` + 变更说明 |
| 2 | 门禁复跑 | 宿主侧在**新版本**上 run/batch（≥2 工况）→ gate，拿到 `metricsHash` |
| 3 | 证据对齐 | `manifest.gateEvidence.hash === gate.metricsHash`（对不上 = 证据不是这次的） |
| 4 | 人守门 | `promote` 只能人工发起 |

桥是**单向投递**：它保证"会话建好、goal 建好、首轮已发"，不保证任何结果，也不提供进度查询。
**"会话还在跑 / 会话结束了"是执行体的生命周期，不是任务的完成判据。**

---

## 8 失败语义四档

| 终态 | 含义 | 痕迹必须包含 | 谁来处理 |
|---|---|---|---|
| `done` | 产物齐 + 门禁 pass + 证据对齐 | 版本目录、`runId`、`metricsHash`、gateEvidence、变更说明 | 转 `gated(pass)`，等人工 promote |
| `needs-review` | 有产物但门禁没过（或过了但有降权项） | `failed[]` 逐条带 `reason + detail + suggest` | 人看 `suggest` 决定：改判据？改模型？弃版？ |
| `failed` | 没产出可用产物（预算爆、桥不通、脚本崩） | 失败阶段 + 原始错误 + 日志路径 + 已落盘的部分 | 人决定重跑或换执行体 |
| `degraded` | 结果可用但**有降级项** | **降级清单逐条列在证据里**：`[{key, reason, criterionId, detail}]` | 人可以接受降权，但报告里不许写成干净 PASS |

**`degraded` 的三条硬要求**：

1. 降级项必须在证据对象里**逐条列出**，不许只写一个布尔；
2. `verdict` 必须是 `DEGRADED` 而不是 `PASS`（降权后的 PASS 不能伪装成干净 PASS）；
3. 报告正文必须有一句人能读懂的话："本次结论有 N 项降权，分别是……"。

典型降级来源：知识库该键有**未裁决冲突**、调用方显式声明降级、判据用 `required:false` 放过。
**DEGRADED ≠ PASS**；把它写成 PASS 是审计里最容易翻车的一条。

---

## 9 promote 前置断言：指针 + 三条最容易漏

八条断言的完整表（`manifest_missing / manifest_incomplete / gate_missing / gate_not_passed /
gate_evidence_mismatch / not_a_human_session / backtest_* / version_already_stable`）
不在这里重复展开，**见 `references/06-gates-and-evidence.md` §7.2**。

三条最容易漏的：

| # | 漏法 | 后果 | 自查方法 |
|---|---|---|---|
| 1 | 门禁过了但**忘了回写** `manifest.gateEvidence.hash` | promote 以 `gate_evidence_mismatch` 拒绝；前面所有 run 白跑 | `jq -r .gateEvidence.hash manifest.json` 与 gate 回体的 `metricsHash` 逐字比较 |
| 2 | 目标 `stable/<name>/<ver>/` **已存在** | `version_already_stable`；有人会想"我先删掉再 promote"（这违反 V4） | promote 前先 `test -d` 目标目录；存在就发新版本号，不是删旧的 |
| 3 | `actor` 不是人工会话（脚本里写死 `'user'` 冒充） | 一旦有"程序自称是用户"的通道，整条证据链失效 | 工具面**不提供** promote；只有人工会话里的脚本能传 `'user'` |

> 补充两条容易被当成形式主义的：
> **哈希必须来自产物自身**（从 `manifest.gateEvidence` 读），不要硬编码进脚本——硬编码的脚本会在下一次迭代里
> 把上一版的哈希搬进新版 manifest，"证据随行"变成"证据随脚本"。
> **审计行必须事后可读**：`{action:'promote', at, actor, scope, from, to, evidence:{gateRun, gateHash, reviewNote}}`
> 落在 `audit/<YYYY-MM>.jsonl`，追加式、谁都不删。

---

## 10 回滚与热替换

| 迁移策略 | 语义 | 适合 | 代价 |
|---|---|---|---|
| `finish-then-switch` | 当前时间轴跑完再切（别名 `catchup`） | 切版本不能有断点 | 等待时间长 |
| `checkpoint-restart` | 从检查点重启，时间轴连续（**默认**） | 通用；回滚固定用它 | 检查点必须良态 |
| `parallel-verify` | 新旧并行跑一段，比对后再切 | 高风险版本、控制策略 | 双倍算力 |

```text
回滚 = 把指针指回旧版本，不是修改旧版本
  · 目标解析：未显式给 toSolverRef 时，取 journal 里最后一条 setSolverRef 且 to ≠ 当前
  · 找不到 → 报"没有可回退的 solver 历史" + 下一步建议（不许假装回滚成功）
  · 固定 migration:'checkpoint-restart'，marker 打 rollback:true
  · 审计 action:'rollback'，回带实测恢复耗时
```

三条纪律：

1. **marker 两族**：`solver-change` / `policy-change`——换引擎和换规则必须能分开查。
2. **恢复后只能进 `paused`**，不能直接 `running`：`recover()` 的合法路径是 `faulted → paused`。
   理由是恢复出来的状态是否可信需要人看一眼，自动续跑会把一次不确定变成一段不可信数据。
3. **热替换不改证据**：切换本身写审计与 marker，但**不写**任何门禁证据。
   证据只能由"在某个具体版本上跑出来的一次运行"产生。

---

## 11 并发与单飞

| 场景 | 正确行为 | 错误行为 |
|---|---|---|
| 引擎 running/paused 时改面板/参数 | **BUSY 拒绝**，要求先 stop 或开新记录 | 悄悄改掉，帧序列前后不自洽 |
| 同一求解器同时两个迭代任务 | **single-flight**：第二个直接拒，回"已有一个迭代在跑" | 两个任务抢同一个版本号 → 覆盖 |
| 历史任务的结果回填选中态 | 只回填**当前** jobId 的选中态 | 旧任务的回包把用户刚选的新执行体顶掉 |
| 重启后 | 从落盘的任务视图恢复（案例 `goals/last-iteration.json` + `iterJobView()`） | 重启即"任务丢失"，人不知道上次跑到哪 |

**为什么必须单飞**：迭代是"读基准 → 算新版本号 → 建目录"三步，
两个并发任务会在算版本号这一步读到同一个 `0.4.0`，然后第二个的 `copytree` 撞上第一个的目录。
V2（目录已存在即拒绝）会拦住覆盖，但结果是一个任务莫名失败——用户看到的只是"偶发错误"。

判据：并发触发两次迭代 → **恰好一个** `running`，另一个带明确 reason 被拒；磁盘上不出现两个同版本目录。

```js
// single-flight：用一次原子落盘的锁，而不是内存布尔（重启后内存布尔会归零）
if (existsSync(lockPath)) {
  const held = readJson(lockPath);
  if (!isStale(held, TTL_MS)) return reject(`已有一个迭代在跑：${held.jobId}`);
}
writeAtomic(lockPath, { jobId, startedAt: Date.now() });   // temp → fsync → rename
try { return await runIteration(job); } finally { rm(lockPath, { force: true }); }
```

**锁必须落盘**：内存锁在重启后归零，两个任务会在重启窗口里同时进场。
**锁必须带 TTL**：进程被强杀会留下死锁，"永远忙"和"没有锁"一样糟。

---

## 12 预算与恢复

| 预算 | 典型值 | 管什么 | 超了怎么办 |
|---|---|---|---|
| 单请求超时 | 30 s | 一次调用永远不回 | 只失败该请求，进程不死（`SIMUFORGE_BUSY`） |
| 启动超时 | 10 s | 子进程起不来 | `SOLVER_MISSING`，带原始错误 |
| 整次 run 墙钟预算 | 30 min（工具面默认 10 min，可覆盖） | 每次都准时回、但永不结束 | 先发 `checkpoint` 再杀；超预算抛 `SIMUFORGE_QUOTA` |
| 检查点宽限 | 5 s | 到期后等 checkpoint 的时间 | 等到超时也必杀，不许无限等 |
| 单步墙钟 | 2 s | 单步卡死 | 记超时；**超时按失败结算**，不是"跳过这一步" |

**恢复语义（三条硬要求）**：

1. **续跑同一时间轴**：`t` 由 `tick × dt` 算出，**绝不读墙钟**；恢复后从 `tick` 继续，不是从"现在几点"继续。
2. **只收良态检查点**：metrics 全有限的那份才成为恢复点；含非有限值的落 `lastFault`，**永不**被恢复。
3. **超时按失败结算**：预算到期 → 先 checkpoint 再终止 → 该次 run 记 `failed`（或 `degraded` + 明说未完成），
   不许记 `done` 后再补一句"其实没跑完"。

```text
可用恢复点的判据：schemaVersion 一致 ∧ state 非空 ∧ solverRef 与当前一致 ∧ finite !== false
保留条数上限 8（超出按时间淘汰）——保留太多等于没有"最后良态"，保留太少等于一崩全丢。
```

判据：`kill` 掉求解器 → 用 `checkpoint/last-good.json` restore → 续跑 N 步的 `metricsHash`
必须与"不间断跑 N+M 步里后 M 步"一致；不一致说明 `t` 或被恢复状态里混进了墙钟/随机数。

---

## 13 反模式

1. 🚫 **在 `candidate/` 上就地改**（"就改一行参数，不用发版本"）。证据立刻与产物脱钩。
2. 🚫 **同名同版本覆盖**，或为了 promote 先删掉已存在的 `stable/<name>/<ver>/`。
3. 🚫 **在 `stable/` 上修 bug**。要修就发新版本；stable 只增不改。
4. 🚫 **让 Agent 自己 promote**，或用脚本伪造 `actor:'user'`。有一条这样的通道，证据链全部失效。
5. 🚫 **单工况宣称稳健**，或只跑 S3 精度不跑 S5 守恒。
6. 🚫 **为了过门禁调阈值**（守恒/热力学是硬门禁，不许交易），或用加权平均把 FAIL 稀释成 PASS。
7. 🚫 **门禁过了忘回写 `gateEvidence.hash`**，或把上一版的哈希硬编码进 promote 脚本。
8. 🚫 **把 `ok:true` / `accepted:true` 当投递成功**，不查四条断言；用 `delivered` 冒充 `gated`。
9. 🚫 **轮询会话判完成**（"会话结束了所以做完了"）。完成判据只有产物 + 门禁 + 人。
10. 🚫 **把 DEGRADED 当 PASS 汇报**；降级项不列清单只写一个布尔。
11. 🚫 **预算到期记 `done`**，或超时后跳过该步继续跑。
12. 🚫 **并发跑两个迭代**抢同一个版本号；或让历史任务的回包改掉用户当前选中态。
13. 🚫 **执行体探测失败时报"可用"**；或没有 CLI 时装一个永远转圈的按钮。
14. 🚫 **回滚时改旧版本内容**（回滚只回退指针）；恢复后直接进 `running`。

> 最后一条纪律：迭代的成功标志不是"模型更好了"，而是**"多了一个可以指、可以退、可以复算的版本"**。
> 指不到、退不回、算不出的改进，下个季度会以同样的成本再来一次。
