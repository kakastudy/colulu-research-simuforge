# Goal 交接包 · <goalId>

> 执行体读这一份，人审这一份。渲染成 markdown 后**必须含四段**：`## objective` / `## 现状` / `## 约束（硬）` / `## 完成判据`。
> 缺任一段视为不合格，不许投递（`references/07-iteration-and-promote.md` §6.1）。
> 与 `goal-contract.yaml` 的关系：契约是母本，交接包是这一次迭代的切片；两者的版本号必须一致，不一致就是两份互相矛盾的指令。
> 落盘位置：`.simuforge/goals/<goalId>.yml`（结构化）+ `<goalId>.md`（本模板渲染结果）。
> **品牌**：`objective` 首句用短名 `SimDex · <系统名称>`；改名的系统不得在交接包里出现旧名（`references/16-naming-and-branding.md`）。

```yaml
goalId: <goalId>
system: "SimDex · <系统名称>"                  # 短名；slug 用 simdex-<domain>
baseVersion: solver:<name>@<from-version>     # 从哪个版本出发
newVersion: <to-version>                      # 目标版本号，必须不存在
contractVersion: <与 goal-contract.yaml 一致>
createdAt: <ISO-8601>
createdBy: <agent-session-id / user>
executor: <local-worker | headless-session | client-bridge>   # 三种执行体共用同一份契约
```

---

## objective

一句话，四件事齐全（在哪个领域 / 交付什么 / 怎么算过 / 权限边界）：

> 在 `<domain>` 下为 `<变量或位置>` 交付求解器 `<newVersion>`，使 gate 在 `<k≥2>` 个互异工况上 pass，
> 且 `falsePositive = 0`；只写 `candidate/`，promote 只能人工发起。

写不进去的三个信号：不知道交付版本号、不知道几个工况、不敢写"只写 candidate"。任缺一个，先回去补 `goal-contract.yaml`。

---

## 现状

```yaml
context:
  baseVersion: solver:<name>@<from-version>
  newVersion: <to-version>
  window: { startRow: <int>, steps: <int>, validSteps: <int> }   # 采样窗口；空窗口直接失败，不发新版本
  windowRmse: { <metric>: <数值> }                                # 现状，不是愿望
  appliedChanges:                                                 # 已确定要应用的（可空）
    - { param: <参数名>, value: <数值>, reason: "<一句人话依据>" }
  llmNote: null                                                   # 没调模型就写 null，不要省略这个键
  lastRuns:                                                       # 已有的证据坐标，不是结论
    - { runId: run-<YYYYMMDD-NNN>, gate: S5, verdict: PASS|FAIL|DEGRADED, metricsHash: "sha256:..." }
  knownFailures:                                                  # 上一轮卡在哪一条判据上
    - { criterion: <id>, reason: <封闭词表 reason>, detail: "<差多少>" }
```

三条纪律：
1. **现状写数字不写形容词**。`windowRmse: 5.94` 有用，`效果一般` 无法判读。
2. **证据坐标三段齐**：`runId` + `metricsHash` + `gateId`；缺一段的结论按"未通过"处理。
3. **`knownFailures` 要带 reason 与差值**，否则下一个执行体会把同一个坑再踩一遍。

---

## 约束（硬）

违反任一条，结果一律不接受（不谈判、不"下不为例"）：

- [ ] 只允许写 `draft/` 与 `candidate/`；`stable/` 只读，任意写入都是越界。
- [ ] 禁止修改领域包的单位、量纲、守恒阈值；要改就先改 `goal-contract.yaml` 并升版。
- [ ] 禁止调高任何硬门禁阈值以通过判定（守恒 / 有限性 / 物理域是一票否决）。
- [ ] 自检必须 **≥2 个互异工况**，且告警落点互不相同；单工况不得下结论。
- [ ] `manifest.gateEvidence.hash` 必须等于该次 `gate.metricsHash`，不许自己算一个填进去。
- [ ] `promote` 只能由人工会话发起；Agent 不得自称已 promote，不得伪造 `actor: 'user'`。
- [ ] 数据/参数取不到的字段写"缺失/降级"，**不许用 0 或默认值填平**。
- [ ] 结论必须能指到 `runId + metricsHash + gateId`；指不到就当没通过。

允许做的：跑 `simuforge_run` / `simuforge_batch` / `simuforge_gate`、写候选版本、写变更说明、**提名**给人审。

---

## 完成判据

判据名必须与领域包同名（`domain.json` 的变量表 → 求解器 metrics 键 → 判据 `metric` 三层同名）。

```yaml
acceptance:
  - stage: S2
    criteria:
      - { id: no_nan_inf, check: no_nan_inf, required: true }
      - { id: energy_conserved, check: conservation_residual, metric: "<residual_metric>", op: "<=", value: 0.02, required: true }
  - stage: S3
    criteria:
      - { id: <rmse_main>, metric: "<rmse_metric>", op: "<=", value: 1, required: true }
      - { id: false_positive_zero, metric: "<false_positive_metric>", op: "<=", value: 0, required: true }
  - stage: S4
    criteria:
      - { id: <rmse_holdout>, metric: "<holdout_rmse_metric>", op: "<=", value: 1, required: true }
      - { id: no_regression_vs_baseline, metric: "<regression_ratio_metric>", op: "<=", value: 1.2, required: true }
  - stage: S5
    criteria:
      - { id: grid_independence, check: grid_independence, tol: 0.01, required: true }
      - { id: topology_readable, check: topology_readability, maxCrossings: 12, required: true }
  - stage: S6
    criteria:
      - { id: no_nan_inf_final, check: no_nan_inf, required: true }
      - { id: <replay_identical>, metric: "<replay_determinism_metric>", op: "<=", value: 0, required: true }
  - deliverable:
      path: candidate/<name>/<newVersion>/
      mustContain: [manifest.json, 变更说明.md, 复跑脚本]
      evidence: "manifest.gateEvidence.hash == 最后一轮 gate.metricsHash"
```

**交付判定（全部满足才算完成）**：

1. 每条 `required: true` 的判据在**每个**工况上 `PASS`（不是"平均通过"）。
2. `verdict` 为 `PASS`；`DEGRADED` 必须写清降权原因，不许当 `PASS` 汇报。
3. 相对基准不退化：`new_metric <= baseline_metric × (1 + 0.2)`。
4. 四件交付物齐：候选目录 + `manifest.json` + 变更说明（每条改动带一句人话理由）+ 复跑脚本。
5. 未完成时，回一份**可读的失败报告**：哪条判据、差多少、下一步做什么——禁止只回"继续努力"。

**投递四条断言**（回执里逐条核，`ok:true` 不算投递成功）：

```text
assert(res.sessionId)          # 会话建了
assert(res.goalId)             # goal 建了（null = 只是普通会话，没有 goal-round driver）
assert(res.goalMode === true)  # 桥自己承认是 goal 模式
assert(res.attached !== false) # false = 没挂进工作区；null = 无法确认，必须告警
```

任一不满足 → 记 `delivered-degraded` 并明说原因（`references/07` §7、`references/10` §7.1）。
