# 06 · 门禁与证据：结论只是提案，哈希才是证据

> 这一篇是整条链的裁判席。任何"通过"都必须能回答三个问题：
> **哪一次运行？哪个指标哈希？哪一条判据？** 答不出来 = 未通过。

---

## 1 六级门禁（S1–S6）

### 1.1 分级语义

| 级 | 查什么 | 典型判据 | 特性 |
|---|---|---|---|
| **S1 契约** | 领域定义是否自洽 | 变量表/单位/守恒关系齐备；类型检查通过；三层同名 | **前置**：不过禁止开始一切工作 |
| **S2 基线** | 标称工况下是否正常 | KPI 达标率、守恒误差、无振荡/撞边界 | 最容易被跳，最致命 |
| **S3 精度** | 对实测的拟合水平 | 逐通道 RMSE/MAE，对照**噪声底** | 可交易，但必须与 S4 同时成立 |
| **S4 泛化** | 换段数据/换工况是否还成立 | 留出窗口（时间块，非随机）同样达标 | 单工况通过一律不算通过 |
| **S5 守恒与鲁棒** | 物理一致性与数值稳定性 | 质量/能量残差、有限性、物理域、扰动不发散 | **硬门禁，一票否决** |
| **S6 证据** | 结论是否可追溯 | `gateEvidence.hash == metricsHash`；数据集哈希绑定 | 缺证据 = 未通过 |

> **实现事实**：SimuForge 的 `gate` 只把 `stage` 当字符串记账（`S1..S6` 六级词表在，逐级语义不在代码里）。
> 也就是说：**分级语义靠你按本文档执行**，平台不会替你检查"你这条判据是不是 S4 该有的"。
> 这也是为什么这一篇必须写清每级该放什么判据。

### 1.2 每条判据挂在哪一级（可直接照抄）

| 级 | 判据示例（`id` / `check|metric` / `op` / `value` / `required`） |
|---|---|
| S1 | `contract_complete`（脚本检查，不在 gate 里）：三层同名差集为空、每变量有单位、每守恒有残差指标 |
| S2 | `no_nan_inf` · `energy_conserved`（`conservation_residual` ≤ 0.02）· `mass_conserved` ≤ 0.001 |
| S3 | `rmse_T` ≤ 6（K）· `mae_duty` ≤ 3（%）· `false_positive` == 0 |
| S4 | `rmse_T_holdout` ≤ 8 · `rmse_T_lowload` ≤ 8 · `no_regress_rmse` ≤ 1.2×baseline |
| S5 | `grid_independence`（`rmse` 变化 ≤ 1%）· `topology_readable`（overlap=0, crossings ≤ 12）· `extrapolation_bounded` |
| S6 | `evidence_aligned`（脚本检查 `manifest.gateEvidence.hash == gate.metricsHash`） |

**判据必须来自 run 的 metrics**。门禁函数没有 `metrics` 入参；传了会抛 `SIMUFORGE_IMMUTABLE`（源码事实）。
`simuforge_evaluate` 可以给你"自评"，但**不写门禁证据**——自评不等于过门禁。

---

## 2 判据条目 schema（v1）

```jsonc
{
  "id": "energy_conserved",          // ✅ 唯一 id；缺 id 整阶段直接报错
  "check": "conservation_residual",  // 与 metric 二选一
  "metric": "能量残差",               // 必须是已声明的变量名
  "op": "<=",                        // <= < >= > == !=  （缺省 <=）
  "value": 0.02,                     // 阈值（metric 形态必填）
  "required": true,                  // 缺省按 true
  "tol": 0.01,                       // grid_independence 用（缺省 0.01）
  "maxCrossings": 12,                // topology_readability 用（缺省 12）
  "knowledgeKey": "kinetics.Ea"      // 可选：绑知识键，冲突未裁决 → 降权 DEGRADED
}
```

### 2.1 四个内置结构化检查

| check | 输入 | 判法 | 失败 reason |
|---|---|---|---|
| `no_nan_inf` | run 的全部 metrics | 任何数值 `!isFinite` 即失败；一个数值指标都没有 → `unknown` | `non_finite_metric` |
| `conservation_residual` | `metrics[criterion.metric ?? "能量残差"]` | `compare(op ?? "<=", observed, value)` | `conservation_residual_exceeded` |
| `grid_independence` | `checks.grid_independence.levels[]`（≥2 级） | 取最细两级，`|new−prev|/max(|prev|,|new|) ≤ tol` | `grid_independence_missing` / `grid_independence_not_reached` |
| `topology_readability` | `checks.topology_readability = {overlapping, crossings}` | `overlapping==0 && crossings <= maxCrossings` | `topology_not_readable` |

**`grid_independence` 的意义**：它回答"我的答案是网格的产物还是物理的产物"。
只有 1 套网格 → 直接失败（`仅 N 套网格，无法判定`），不是"通过"。

---

## 3 PASS / FAIL / DEGRADED 的判定（四桶）

```text
passed[]    通过
unknown[]   没测到（不是通过，也不是算错）—— 缺指标、缺输入
failed[]    明确失败 且 required !== false
advisory[]  明确失败 但 required === false（不拦，但记账）
```

规则：

1. `unknown` 在 `required` 时**额外**转成 `failed`，并各自带 `suggest`（"下一步做什么"）。
2. `required:false` 的不达标进 `advisory`，不判 FAIL —— 用于"建议项"。
3. 阶段裁决：`pass = (failed.length === 0)`；`verdict = pass ? (degraded.length ? "DEGRADED" : "PASS") : "FAIL"`。
4. `DEGRADED` 的两个来源：调用方声明 `degraded`，或**知识冲突未裁决**（判据绑了 `knowledgeKey` 且该键有冲突）。
   **降权后的 PASS 不允许伪装成干净 PASS**。

### 3.1 失败必须带修法

任何 `failed` 元素恒为 `{id, reason, detail, suggest}`，`suggest` 非空（空则门禁自身抛错）。
这条设计的意义：**拒绝要可执行**。看到 `FAIL` 却不知道下一步，等于没判。

### 3.2 失败 reason 词表（封闭）

`non_finite_metric` · `conservation_residual_exceeded` · `grid_independence_missing` ·
`grid_independence_not_reached` · `topology_not_readable` · `unknown_check` · `unknown_operator` ·
`above_threshold` · `not_measured`

---

## 4 三条铁律（违反任一条，门禁就不再是门禁）

1. **一票否决**：硬门禁（守恒/有限性/物理域）任一条 FAIL → 整体 FAIL，不做加权平均。
2. **单工况不算证据**：≥2 个互异工况，且**告警落点互不相同**——否则无法区分"稳健"与"碰巧"。
3. **审判者不吃被告的饭**：判据只能来自 run 产出的指标，不能由调用方把数字喂进来。

补充第四条（工程经验）：**不得相对基准退化**。

```text
绝对判据： new_metric ≤ limit
相对判据： new_metric ≤ baseline_metric × (1 + tol)      # tol ≈ 0.2
```

只设绝对阈值会漏掉一整类坏改动：**改完还在阈值内，但比改之前更差**。
没有这一条，系统会缓慢地"合法地"变坏。

---

## 5 证据链：五个环，一个都不能省

```text
run（参数 + 种子 + domainHash + datasetHash）
  → metrics + metricsHash（宿主对 runs/<runId>/metrics.json 的 metrics 做 canonical sha256）
  → gate（S1..S6，逐条判据）
  → gateEvidence { hash, runId, batchId?, result }
  → manifest.gateEvidence
  → promote（人工）→ stable/<name>/<version>/promoted.json + audit/*.jsonl
```

| 环 | 落在哪 | 缺失后果 |
|---|---|---|
| runId | `.simuforge/runs/<runId>/`（`manifest.json` / `metrics.json` / `log.txt` 缺一不可） | 无法重放 |
| metricsHash | `runs/<runId>/metrics.json` 的 `metricsHash` | 无法证明"证据是这次跑的" |
| datasetHash | 由调用方绑定进门禁证据 | "同一模型换数据变好"无法区分是模型变了还是数据变了 |
| gateEvidence | `manifest.gateEvidence.hash` | promote 必被拒（`gate_evidence_mismatch`） |
| promoted.json + audit | `stable/.../promoted.json`、`audit/<YYYY-MM>.jsonl` | 事后无法回答"谁批的、依据哪次运行" |

### 5.1 门禁本身不落盘（重要事实）

`gate` 只返回结果对象，不写文件。真正的落盘发生在 **promote**：
`stable/<name>/<version>/promoted.json` 写 `{promotedAt, candidateRef, gateRun, gateHash, note}`，
并在 `audit/<YYYY-MM>.jsonl` 追加一行 `{action:'promote', actor:'user', from, to, evidence:{gateRun, gateHash, reviewNote}, ...}`。

**推论**：跑完 gate 不等于留下证据。**要把 gate 结果写进 manifest 的 `gateEvidence`**，否则下次对不上。

### 5.2 证据预算 800 tokens

单轮证据超预算时会被折叠（`passed` 折成字符串、`degraded` 折成 `[{key,reason}]`），
无 spill 处理则抛 `SIMUFORGE_QUOTA`。**推论**：判据不要写几百条；一个阶段 5–12 条足够，粒度靠阶段划分而不是条目堆积。

---

## 6 成熟度：不要用"验证过"这三个字骗自己

| 级别 | 含义 | 门槛 |
|---|---|---|
| `DRAFT` | 能跑通 | run 出指标 |
| `TESTED` | 自检通过 | ≥2 工况 + 守恒达标 + 双跑一致 |
| `VALIDATED` | 外部可复算 | **公开数据** + 复算脚本 + 数据集哈希可追溯 |
| `PRODUCTION` | 上线可用 | VALIDATED + 人工 promote + 运行期观测正常 |

**规则**：没有公开数据就封顶 `TESTED`，不许自称 VALIDATED。
"我们内部数据验过" ≠ VALIDATED，它是 TESTED（内部数据不可外部复算）。

---

## 7 版本分区与 promote：人守门是架构级隔离

### 7.1 十三个区，三个 actor

| actor | 能做什么 |
|---|---|
| `agent` | 读大部分区；写 `draft`（全权）、`candidate`（只能新增）、`kb`（追加）、`panels`、`audit`（追加）；**`stable` 只读** |
| `user` | 除 `domains`（只读）外基本全权；仍然不能改 `stable` 已有内容（只增不改） |
| `promote` | 只能**新增** `stable/`：它是唯一写入口，且必须有 `actor:'user'` 的会话发起 |

### 7.2 promote 的八条前置断言（缺一条就拒）

| 断言 | reason | 触发 |
|---|---|---|
| manifest 是对象 | `manifest_missing` | 没给 manifest |
| manifest 四字段齐 | `manifest_incomplete` | 缺 `schemaVersion/name/version/entry` |
| 有门禁结果 | `gate_missing` | 没给 `gateResult` |
| 门禁已通过 | `gate_not_passed` | `gateResult.pass !== true` |
| **哈希对齐** | `gate_evidence_mismatch` | `manifest.gateEvidence.hash !== gate.metricsHash` |
| **人发起的会话** | `not_a_human_session` | `actor !== 'user'` |
| 回测通过（控制计划） | `backtest_missing` / `backtest_not_passed` / `backtest_scenarios_missing` | 控制 scope 且回测 <2 场景或未过 |
| 目标未被占用 | `version_already_stable` | `stable/<name>/<version>/` 已存在 |

### 7.3 为什么"工具面不提供 promote"

只要存在一个"程序自称是用户"的接口，前面的证据链就全部失效——
因为这个通道可以绕过门禁、绕过人、绕过审计，直接把坏版本送进 stable。
所以这是**设计选择**，不是技术限制。Agent 能做的是：生产候选、跑门禁、**提名**、写变更说明。

### 7.4 回滚

- 回滚 = 把指针指回旧版本，**不是修改旧版本**。
- 没有历史时不许假装回滚：必须报 "面板没有可回退的 solver 历史" 并给下一步。
- 迁移策略固定为 `checkpoint-restart`（从检查点重启，时间轴连续）。

---

## 8 门禁调用序列（可直接照做）

```text
① simuforge_run({ manifest|manifestPath, ticks, dt, spec, seed })
   → runId（写入 .simuforge/runs/<runId>/）
② simuforge_gate({ stage:"S2", runId, criteria:[…] })
   → { pass, verdict, failed[], metricsHash, runId }
③ 把 metricsHash 写进候选 manifest 的 gateEvidence.hash
④ 第二个工况重复 ①②③ → simuforge_batch 一次跑 ≥2 场景更省事
⑤ simuforge_evaluate({ runId, baselineRunId })  ← 相对基准不退化检查
⑥ 人工会话发起 promote（工具面无通道）
```

**最容易漏的一步**：③。没有它，④⑤都白跑，promote 会以 `gate_evidence_mismatch` 拒绝。

---

## 9 反模式

1. 🚫 只跑 S3 精度，不跑 S5 守恒（"指标好看"最容易掩盖物理破裂）。
2. 🚫 单工况 pass 就写"验证通过"。
3. 🚫 把 `simuforge_evaluate` 的自评当门禁证据。
4. 🚫 为了过门禁调阈值（硬门禁不可交易）。
5. 🚫 用加权平均把 FAIL 稀释成 PASS。
6. 🚫 改完不检查相对基准退化。
7. 🚫 门禁过了但忘了回写 `gateEvidence.hash`。
8. 🚫 在 `stable/` 上就地改。
9. 🚫 让 Agent 自己 promote，或用脚本伪造 `actor:'user'`。
10. 🚫 把 DEGRADED 当 PASS 汇报（降权不是通过）。

---

## 10 一页验收卡

```text
[ ] S1：三层同名探针差集为空
[ ] S2：no_nan_inf + 守恒残差 ≤ 阈值
[ ] S3：精度指标对照噪声底（不是对照愿望）
[ ] S4：≥2 互异工况，落点不同；留出集是时间块
[ ] S5：grid_independence ≥2 级网格；topology 可读；外推有界
[ ] S6：manifest.gateEvidence.hash == gate.metricsHash
[ ] 相对基准不退化（含 20% 容差）
[ ] 成熟度与数据可得性一致（无公开数据 ≤ TESTED）
[ ] 每条 failed 都有 suggest
[ ] promote 由人工会话发起，audit 有记录
```
