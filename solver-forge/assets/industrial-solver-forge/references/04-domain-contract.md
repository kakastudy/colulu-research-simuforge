# 04 · 领域包契约：物理量的唯一真相

> 领域包是 L1 层，也是**换领域时唯一该改的文件**。
> 判据（R6.1）：新领域接入，`SKILL.md`、骨架代码、服务层、UI 一行不改——只改 `domain.json` 与阈值表。

---

## 1 它在拦什么

| 症状 | 没有领域包的后果 | 有领域包之后 |
|---|---|---|
| 单位漂移 | 求解器输出 K，前端按 ℃ 显示，全员看错 273 | 单位写在 `variables[].unit`，UI 只从契约取 |
| 指标名拼错 | 门禁查 `energyResidual`，求解器上报 `energy_residual`，**门禁静默通过** | 三层同名 + 探针双向差集 |
| 阈值散落 | 温度上限在代码里、在 UI 里、在文档里各一个 | 阈值只在 `gates[]` 里 |
| 拓扑与模型不符 | 图上 5 个节点，模型里 4 个 | `topology.nodes[].id` 与求解器节点 id 一一对应 |

---

## 2 完整字段表（v1，与工作台校验器一致）

```jsonc
{
  "id": "heatex",                    // 必填 · 领域 id，与 spec.domain 同词表
  "name": "换热网络",                 // 必填 · 显示名
  "version": "3.0.0",                // 必填 · 契约版本（改动即升版）
  "solverProtocol": "v1",            // 必填 · 只支持 v1

  "variables": [                     // 必填 · 变量表，是全部单位的唯一来源
    { "name": "T.furnace",  "unit": "degC", "kind": "state",  "range": { "min": 0, "max": 900 } },
    { "name": "换热负荷",    "unit": "W",    "kind": "output" },
    { "name": "Q.furnace",  "unit": "W",    "kind": "input",  "range": { "min": -1e9, "max": 1e9 } },
    { "name": "C.furnace",  "unit": "J/K",  "kind": "param",  "range": { "min": 1,   "max": 1e9 } }
  ],

  "conservation": ["energy"],        // 必填 · 守恒律 id 列表（与 gates 里的 check 呼应）

  "topology": {                      // 必填 · 节点 id 三层一致
    "nodes": [ { "id": "furnace", "x": 0, "y": 0 } ],
    "edges": [ { "from": "furnace", "to": "hot-loop", "kind": "stream" } ]
  },

  "gates": [                         // 必填 · 门禁判据（两种形态）
    { "id": "no_nan_inf",       "check": "no_nan_inf",             "required": true },
    { "id": "energy_conserved", "check": "conservation_residual",  "required": true },
    { "id": "furnace_limit",    "metric": "最大温度", "op": "<=", "threshold": 600, "required": true },
    { "id": "duty_reported",    "metric": "换热负荷", "op": ">=", "threshold": 0 }
  ],

  "properties": [                    // 可选 · 方程清单（人读 + AST 审计锚点）
    { "id": "lumped_capacity", "expression": "C * dT/dt = Q + sum(UA*(T_other-T))", "unit": "W" }
  ],

  "operators": [                     // 可选 · 数值算子声明
    { "id": "explicit_euler", "order": 1, "note": "solver sub-steps instead of trusting caller dt" }
  ],

  "couplings": [                     // 可选 · 跨节点耦合
    { "id": "heat_exchange", "fromKind": "stream", "toKind": "stream", "parameter": "UA", "unit": "W/K" }
  ]
}
```

### 2.1 字段细则

| 字段 | 必填 | 枚举/约束 | 常见错误 |
|---|---|---|---|
| `id` | ✅ | 小写 kebab；与 `spec.domain`、`plant.domain`、目录名一致 | 目录叫 `heatex`，`id` 写 `heatex-net` |
| `version` | ✅ | 语义化；**改任何字段都升版** | 就地改不升版 → 旧证据对不上 |
| `variables[].kind` | ✅ | `state` \| `output` \| `input` \| `param` | 把 `param` 写成 `state`（面板会显示成曲线） |
| `variables[].unit` | ✅ | SI 或明确派生单位；无量纲写 `"1"` | 写 `"℃"` 与 `"degC"` 混用 |
| `variables[].range` | 建议 | `{min,max}`，状态量强烈建议 | 无 range → 无法做物理域门禁 |
| `gates[].check` | 二选一 | `no_nan_inf` \| `conservation_residual` | 自己编 check 名 → 校验失败 |
| `gates[].metric` | 二选一 | 必须是 `variables[].kind ∈ {output,state}` 的名字 | 引用 `input` 的 metric |
| `gates[].op` | ✅ | `<=` `>=` `==` `<` `>` | 写 `≤`（Unicode）→ 解析失败 |
| `gates[].threshold` | ✅ | 数值；单位继承 metric 的单位 | 阈值单位与 metric 不一致（温度 K vs ℃） |
| `required` | 建议 | 缺省按 `false` 处理；硬门禁必须 `true` | 守恒门禁漏写 required → 只警告不拦 |

---

## 3 三层同名：唯一的自动化缺陷拦截点

```text
domain.json 的 metric 名  ==  求解器上报的 metrics 键  ==  门禁 gates[].metric
```

任一层拼错，**门禁会静默通过**（找不到指标 = 没有违规），这是最贵的一类 bug。

### 3.1 探针（必须进 CI）

```text
跑一次 run → 取 run.metrics 的键集合 M
取 domain.variables(kind∈{state,output}).name ∪ domain.gates[].metric 的集合 D
断言 D \ M = ∅（领域声明了但求解器没报）
断言 M \ D = ∅（求解器报了但领域没声明）—— 允许白名单例外，但必须显式登记
```

脚本：`scripts/probe-metrics.mjs`（本插件自带，读 `runId` 与 `domain.json` 直接判）。

### 3.2 拓扑同名的第二条探针

`domain.topology.nodes[].id` 必须与求解器 `init` 回执里的 `nodes[]` 集合相等。
不等 → 面板上的节点会绑到不存在的量，显示为空且不报错。

---

## 4 守恒律怎么写才算"可判定"

**不合格**：`"能量守恒"`、`"质量平衡"`、`"满足热力学第二定律"`。

**合格**（三要素齐）：参考系 + 残差定义 + 阈值。

```jsonc
"conservation": ["energy", "mass"],
"gates": [
  { "id": "energy_conserved", "check": "conservation_residual",
    "metric": "能量残差", "op": "<=", "threshold": 0.02, "required": true },
  { "id": "mass_conserved",   "check": "conservation_residual",
    "metric": "质量残差", "op": "<=", "threshold": 0.001, "required": true }
]
```

| 守恒律 | 参考系 | 残差定义（写进代码） | 典型阈值 |
|---|---|---|---|
| 质量 | 控制体 / 全流程 | `|Σṁ_in − Σṁ_out − dM/dt| / max(Σṁ_in, ε)` | 1e-3 ~ 1e-2 |
| 能量 | 控制体（含散失项） | `|Q_in + Σṁh_in − Q_out − Σṁh_out − dU/dt| / max(Q_in, ε)` | 2e-2 |
| 元素（C/H/O/N） | 全流程 | `|Σ(元素摩尔流)_in − Σ_out| / Σ_in` | 1e-2 |
| 动量 | 控制体 | 压降与体积力平衡 | 5e-2 |
| 电荷（电化学） | 电池回路 | `|ΣI − dQ/dt|` | 1e-3 |

**纪律**：残差必须在**同一离散精度**下累加，且**逐帧上报**，不能只在末帧算一次平均。

---

## 5 变量表怎么建（阶段 0/2 的第一张表）

### 5.1 两层表（人读）

| 物理量 | 变量名 | 单位 | 量纲 | 角色 | 来源/测点 | 备注 |
|---|---|---|---|---|---|---|
| 炉膛温度 | `T.furnace` | degC | Θ | state | TE-101 | 热电偶 |
| 燃料热值 | `LHV` | MJ/kg | L²T⁻² | param | 化验/先验 | 波动 ±8% |

### 5.2 三态归类（决定 UI 与告警方向）

| 态 | 含义 | 例（跨领域） | UI 位置 |
|---|---|---|---|
| **material** | 进出的、可称重的 | 流量、进料量、电流、水量、热流 | 边（stream） |
| **performance** | 设备"能不能干好" | 效率、传热系数 `UA`、内阻、催化剂活性 | 节点副标签 |
| **operational** | 当下实际跑在哪 | 温度、压力、浓度、SOC、负荷 | 节点主指标 |

规则：`u G_n = 0` 这类停机约束属于 operational 的边界，不进 performance。

---

## 6 场景集（≥3 个，落点互异）

| 场景 id | 工况差异 | 期望告警落点 | 证明什么 |
|---|---|---|---|
| `nominal` | 设计工况 | 无告警 | 基线正常 |
| `low-load` | 负荷 50% | `T.furnace` 偏低、效率下降 | 低负荷泛化 |
| `coal-shift` | 燃料热值 −10% | 燃料流量上升、`LHV` 相关 | 参数扰动鲁棒 |
| `sensor-stuck` | 某测点卡死 | 该通道"不宜监测" + 降级计数 | 观测降级路径 |
| `step-load` | 负荷 +20%/10min | 温度超调、控制器饱和 | 动态鲁棒 |

**判据（R3.6 / C6）**：任意两个场景的告警落点**不得完全相同**——否则等于只测了一个工况。

---

## 7 移植到新领域的操作序列

```text
① 写两层表（物理量/变量名/单位/量纲/角色/测点）
② 判范式（P1..P7，见 `11`）→ 写进 project.json
③ 写 domain.json（variables → conservation → gates → topology → properties）
④ 写一个"回声求解器"：init 拿 spec，step 只回 metrics（数值可以先抄实测），确保三层同名探针通过
⑤ 换掉回声求解器为真模型（`05`）
⑥ 加场景（≥3，落点互异）
⑦ 跑 batch → gate → 看哪一级 FAIL
```

第 ④ 步很关键：**先用假求解器把契约打通**，再写真物理。顺序颠倒，会在"契约错"和"模型错"之间反复横跳。

---

## 8 反模式

1. 🚫 单位写在代码注释里、不写进契约。
2. 🚫 同一物理量在不同节点用不同名字（`T_furnace` / `T.furn` / `furnaceT`）。
3. 🚫 阈值写死在求解器（求解器应当"上报"，不该"判定"）。
4. 🚫 把 `param` 当 `state` 上报（参数不该逐帧变化；变了说明它在被反演，应单独声明）。
5. 🚫 守恒律只写文字不写残差指标。
6. 🚫 场景只有一个，或两个场景只是改了个随机种子。
7. 🚫 改 `domain.json` 不升 `version`。

---

## 9 一页模板

见 `templates/domain.json`（可直接复制改）与 `schemas/domain.schema.json`（可直接校验）。
