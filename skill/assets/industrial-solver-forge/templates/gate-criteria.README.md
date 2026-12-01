# gate-criteria.json 填表说明（S1–S6 判据骨架）

> 与 `templates/gate-criteria.json` 同级。骨架结构是 `{ "S1":[...], "S2":[...], … "S6":[...] }`。
> JSON 不支持注释，所以**阶段语义写在键上**——这个包装对象本身就是 `_stage` 注释位：
> 键名即阶段，值是判据数组。单阶段判据不要包装，直接传数组（见 §6 用法）。

> 一句话前提：**结论只是提案，哈希才是证据**。任何"通过"都要能回答"哪一次运行、哪个指标哈希、哪一条判据"。

---

## 1 六级门禁各自查什么（判据挂错级 = 语义失效）

| 级 | 查什么 | 该放什么判据 | 特性 |
|---|---|---|---|
| **S1 契约** | 领域定义是否自洽 | 变量/单位/守恒齐备、三层同名、拓扑同名 | **前置**：不过禁止开始一切工作。多数检查是脚本，不是 gate 条目 |
| **S2 基线** | 标称工况下是否正常 | `no_nan_inf`、`conservation_residual`、关键量有界 | 最容易被跳，最致命 |
| **S3 精度** | 对实测的拟合水平 | 逐通道 `RMSE` / `MAE`（对照**噪声底 σ**，不对照愿望）、`falsePositive = 0` | 可交易，但必须与 S4 同时成立 |
| **S4 泛化** | 换段数据/换工况是否还成立 | 留出窗口（**时间块**，非随机）同样达标、相对基准不退化 | 单工况通过一律不算通过 |
| **S5 守恒与鲁棒** | 物理一致性与数值稳定性 | 守恒残差、有限性、物理域、`grid_independence`、`topology_readability`、外推有界 | **硬门禁，一票否决** |
| **S6 证据** | 结论是否可追溯 | `gateEvidence.hash == metricsHash`（脚本查）、复算一致性、知识冲突已裁决 | 缺证据 = 未通过 |

**实现事实**：`simuforge_gate` 只把 `stage` 当字符串记账（`S1..S6` 词表在，逐级语义不在代码里）。
也就是说分级语义靠你按本文件执行，平台不会替你检查"这条判据是不是 S4 该有的"。

---

## 2 判据条目字段

| 字段 | 必填 | 填什么 | 填错的后果 |
|---|---|---|---|
| `id` | ✅ | 唯一 id（`energy_conserved`、`rmse_main`、`false_positive_zero`…） | 缺 id：整阶段直接报错；重名：`failed[]` 里分不清是哪条 |
| `check` | 至少其一 | 封闭词表：`no_nan_inf` / `conservation_residual` / `grid_independence` / `topology_readability` | 自编 check 名 → `unknown_check`，**不判真也不判假** |
| `metric` | 至少其一 | 必须是该次 run **真实上报**的 metrics 键，且与 `domain.json` 变量名逐字一致 | 拼错 → 门禁静默通过（找不到指标 = 没有违规）。这是最贵的 bug |
| `op` | metric 形态必填 | `<=` `<` `>=` `>` `==` `!=`（ASCII；缺省 `<=`） | 写 `≤`：解析失败 |
| `value` | metric 形态必填 | 数值阈值，单位继承 metric 单位 | 阈值单位与 metric 不一致（K vs ℃）：判据恒真或恒假 |
| `required` | 建议 | 缺省按 `true`。硬门禁必须 `true`；"建议项"写 `false` | 守恒判据漏写/写成 false：只进 advisory，不拦 |
| `tol` | `grid_independence` 必填 | 最细两级结果的相对差上限（缺省 0.01） | 只跑一套网格 → 直接失败（"仅 1 套网格无法判定"），不是通过 |
| `maxCrossings` | `topology_readability` 必填 | 允许的最大相交数（缺省 12） | 不填：`topology_not_readable`，但你说不出允许多少 |
| `knowledgeKey` | 可选 | 绑一个知识键，例如 `kinetics.Ea` | 该键有未裁决冲突 → 阶段降为 `DEGRADED`；**降权后的 PASS 不许当干净 PASS 汇报** |

`check` 与 `metric` 的关系：**至少其一**，不是"恰好其一"。
`conservation_residual` 允许同时写 `check` 和 `metric`，用 `metric` 指定"读哪条残差指标"
（`examples/boiler-demo/gate-criteria.json` 的 `energy_conserved` 就是这种写法）。

---

## 3 四个内置结构化检查（判法与失败 reason）

| check | 输入 | 判法 | 失败 reason |
|---|---|---|---|
| `no_nan_inf` | run 的全部 metrics | 任何数值 `!isFinite` 即失败；一个数值指标都没有 → `unknown` | `non_finite_metric` |
| `conservation_residual` | `metrics[criterion.metric ?? "能量残差"]` | `compare(op ?? "<=", observed, value)` | `conservation_residual_exceeded` |
| `grid_independence` | `checks.grid_independence.levels[]`（≥2 级） | 取最细两级，`|new−prev| / max(|prev|,|new|) ≤ tol` | `grid_independence_missing` / `grid_independence_not_reached` |
| `topology_readability` | `checks.topology_readability = {overlapping, crossings}` | `overlapping === 0 && crossings <= maxCrossings` | `topology_not_readable` |

`grid_independence` 回答的是"我的答案是网格的产物还是物理的产物"。只有 1 套网格 → 直接失败。

---

## 4 四桶与判定（PASS / FAIL / DEGRADED）

```text
passed[]    通过
unknown[]   没测到（不是通过，也不是算错）—— 缺指标、缺输入
failed[]    明确失败 且 required !== false
advisory[]  明确失败 但 required === false（不拦，但记账）
```

1. `unknown` 在 `required` 时**额外**转成 `failed`，并各自带 `suggest`（下一步做什么）。
2. `required: false` 的不达标进 `advisory`，不判 FAIL。
3. 阶段裁决：`pass = (failed.length === 0)`；`verdict = pass ? (degraded.length ? "DEGRADED" : "PASS") : "FAIL"`。
4. `DEGRADED` 两个来源：调用方声明，或判据绑的 `knowledgeKey` 有未裁决冲突。

**失败必须带修法**：每条 `failed` 恒为 `{id, reason, detail, suggest}`，`suggest` 非空。
拒绝要可执行——看到 FAIL 却不知道下一步，等于没判。

三条铁律（违反任一条，门禁就不再是门禁）：
1. **一票否决**：守恒/有限性/物理域任一 FAIL → 整体 FAIL，不做加权平均。
2. **单工况不算证据**：≥2 个互异工况，且告警落点互不相同。
3. **审判者不吃被告的饭**：判据只能来自 run 的指标，不能由调用方把数字喂进来
   （传 `metrics` 会抛 `SIMUFORGE_IMMUTABLE`）。

补充第四条（工程经验）：**不得相对基准退化**——`new ≤ baseline × (1 + 0.2)`。
只设绝对阈值会漏掉"改完还在阈值内、但比改之前更差"这一类坏改动。

---

## 5 模板里的占位与数字

| 占位/数字 | 含义 | 处置 |
|---|---|---|
| `<residual_metric>` / `<mass_residual_metric>` | 守恒残差指标名 | 换成求解器逐帧上报的键；没有质量残差就删掉那条（别留 `required: false` 的假项） |
| `<rmse_metric>` / `<holdout_rmse_metric>` | 精度指标 | 阈值按**噪声底 σ** 标定，不按愿望 |
| `<false_positive_metric>` | 误报计数 | `value: 0` 是门槛不是建议；单工况的 0 没有意义 |
| `<regression_ratio_metric>` | 相对基准比值 | `1.2` = 允许 20% 退化，与 `references/06` §4 一致 |
| `<bounded_metric>` + `1000000` | 物理域上界 | 数字是占位；换成热力学/设备能力给出的真实上界 |
| `<knowledge_layer>.<knowledge_key>` | 知识键 | 没有知识库就删掉这一条，别绑一个空键 |
| `0.02` / `0.001` | 能量/质量残差的通用起点 | 只是起点：必须按本领域噪声底与规范重标 |

模板里**不写**任何真实领域的阈值与设备名——所以你会看到 `<...>` 和 `1000000`。那是故意的。

---

## 6 怎么用这份文件

```text
模板是阶段包装 {S1..S6}；simuforge_gate 的 criteria 要的是数组。用法：

  const pack = JSON.parse(fs.readFileSync('gate-criteria.json','utf8'));
  await simuforge_gate({ stage: 'S5', runId, criteria: pack.S5 });

调用序列（顺序不可倒）：
  ① simuforge_run({ manifestPath, ticks, dt, spec, seed })      → runId
  ② simuforge_gate({ stage:'S5', runId, criteria: pack.S5 })      → { pass, verdict, failed[], metricsHash }
  ③ 把 metricsHash 写进候选 manifest 的 gateEvidence.hash        ← 最容易漏的一步
  ④ 第二个工况重复 ①②③（或 simuforge_batch 一次跑 ≥2 场景）
  ⑤ simuforge_evaluate({ runId, baselineRunId })                  ← 相对基准不退化
  ⑥ 人工会话发起 promote（工具面没有通道）
```

两个容易误判的接线事实：
- `simuforge_evaluate` 给你的是**自评**，不写门禁证据——自评不等于过门禁。
- `simuforge_gate` 的结果**不落盘**。跑完不回写 `gateEvidence.hash`，下次 promote 必被
  `gate_evidence_mismatch` 拒绝。

---

## 7 校验

```bash
py -3 -c "import json;d=json.load(open(r'gate-criteria.json',encoding='utf-8'));print('stages:',list(d));print('counts:',{k:len(v) for k,v in d.items()})"
```

判据不要写几百条：一个阶段 **5–12 条**足够，粒度靠阶段划分而不是条目堆积
（证据预算 800 tokens，超了会被折叠，无 spill 处理则 `SIMUFORGE_QUOTA`）。
