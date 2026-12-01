# domain.json 填表说明（领域包骨架）

> 与 `templates/domain.json` 同级。骨架里所有 `<...>` 都是**合法字符串**，所以它现在就能过
> `schemas/domain.schema.json`——这也是判据：**先让骨架校验通过，再逐个改名**，
> 不要一边改名一边猜结构。
>
> 领域包是 L1 层，也是**换领域时唯一该改的文件**。判据（R6.1）：新领域接入时，
> `SKILL.md`、骨架代码、服务层、UI 一行不改——只改 `domain.json` 与阈值表。

---

## 0 三步用法

```text
① 复制到 .simuforge/domains/<domain>/domain.json（或你项目的 domains/<domain>/ 下）
② 按下面表格逐行替换 <...>；一次只改一类字段（variables → conservation → gates → topology）
③ 跑校验与探针（见 §6），再写第一行求解器代码
```

**顺序纪律**：`variables` → `conservation` → `gates` → `topology` → `properties`。
先写 gates 再写 variables，会写出"门禁引用了不存在的指标"这种难以察觉的错。

---

## 1 顶层字段（8 必填 + 3 可选）

| 字段 | 必填 | 填什么 | 填错的后果 |
|---|---|---|---|
| `id` | ✅ | 小写 kebab 领域 id，例如 `heatex`。必须与 `spec.domain`、`plant.domain`、目录名**逐字一致** | 目录叫 `heatex`、id 写 `heatex-net`：面板/工厂/领域对不上，工具报 `SOLVER_MISSING` 或静默不绑 |
| `name` | ✅ | 显示名，可带中文与括号说明 | 只影响显示；但写成设备名会把领域知识写进展示层 |
| `version` | ✅ | 语义化版本 `0.1.0`。**改任何字段都升版** | 就地改不升版 → 旧门禁证据与新契约对不上，等于证据作废却没人知道 |
| `solverProtocol` | ✅ | 只能是 `"v1"` | 写 `v2`/`1`/`v1.0`：没有任何宿主能跑 |
| `variables` | ✅ | 变量表，见 §2 | 缺一个状态量 → 门禁查不到该指标 → **静默通过** |
| `conservation` | ✅ | 守恒律 id 列表：`energy` / `mass` / `element` / `momentum` / `charge` | 只写文字不写残差指标 = 守恒律不可判定（§4 不合格示例） |
| `topology` | ✅ | 节点与边，见 §3 | 节点 id 与求解器 `nodes[]` 不一致 → 面板节点绑不到量，显示为空且不报错 |
| `gates` | ✅ | 门禁判据，见 §4 | 阈值写进代码而不写这里 → 三处各一个阈值，永远有分歧 |
| `properties` | 可选 | 方程清单 `{id, expression, unit}` | 只写"考虑传质影响"这类文字：S1 不通过（必须是明确数学形式） |
| `operators` | 可选 | 数值算子 `{id, order, note}` | 写 `order: -1`：schema 拒绝（order ≥ 0） |
| `couplings` | 可选 | 跨节点耦合 `{id, fromKind, toKind, parameter, unit}` | `parameter` 指向不存在的变量 → 耦合无法审计 |

---

## 2 `variables[]`（变量表：全部单位的唯一来源）

| 字段 | 必填 | 填什么 | 填错的后果 |
|---|---|---|---|
| `name` | ✅ | 变量名。必须与求解器 `metrics` 键、`gates[].metric`、面板 `bind.fields` **三处逐字一致** | 拼错 = 门禁静默通过（找不到指标 ≠ 违规）。这是最贵的一类 bug |
| `unit` | ✅ | SI 或明确派生单位；无量纲写 `"1"` | `K` 与 `degC` 混用：全员看错 273；`kcal/kg` 与 `MJ/kg` 混用差 4.19 倍 |
| `kind` | ✅ | `state` \| `input` \| `output` \| `param` | 把 `param` 写成 `state`：参数被画成逐帧曲线；把每帧变化的量写成 `param`：反演结果无处安放 |
| `range` | 建议 | `{min, max}`，状态量强烈建议 | 无 range → 无法做物理域门禁（浓度 ∈[0,1]、温度上限这类判据落不下来） |

三态归类的提示（决定 UI 位置，不是 schema 约束）：
`material`（进出的、可称重的）→ 边；`performance`（设备能不能干好）→ 节点副标签；
`operational`（当下跑在哪）→ 节点主指标。规则：停机约束属于 operational 的边界，不进 performance。

---

## 3 `topology`

| 字段 | 必填 | 填什么 | 填错的后果 |
|---|---|---|---|
| `nodes[].id` | ✅ | 节点 id；集合必须等于求解器 `init` 回执的 `nodes[]` | 多一个/少一个：面板绑到不存在的量，显示为空且不报错 |
| `nodes[].x` / `.y` | 可选 | 栅格坐标（不是像素） | 写像素坐标 = 布局协调层被绕过，面板必然叠压 |
| `edges[].from` / `.to` | ✅ | 必须是已声明节点 id | 引用未声明 id：拓扑图画不出这条边，链条"缺一段"却无人报警 |
| `edges[].kind` | 可选 | 链路类型（`stream` / `steam` / `recycle` / …） | `couplings.fromKind` 找不到对应 kind，耦合审计断链 |

领域契约的节点数**可以多于**求解器节点数（操作视角 vs 计算视角），前提是求解器上报的节点
都能在契约里找到——反过来说，契约声明了、求解器不报，就是缺陷。

---

## 4 `gates[]`（门禁判据：两种形态）

| 字段 | 必填 | 填什么 | 填错的后果 |
|---|---|---|---|
| `id` | ✅ | 唯一 id（`no_nan_inf`、`energy_conserved`、`furnace_limit`…） | 缺 id：整阶段直接报错；重名：失败原因对不上号 |
| `check` | 二选一 | 封闭词表：`no_nan_inf` \| `conservation_residual` | 自己编 check 名 → 校验失败；更糟的是静默不判 |
| `metric` | 二选一 | 必须是 `variables` 里 `kind ∈ {output, state}` 的名字 | 引用 `input`/`param`：门禁查不到逐帧值，`unknown` 再转 `failed` |
| `op` | metric 形态必填 | `<=` `<` `>=` `>` `==` `!=`（ASCII） | 写 `≤`（Unicode）：解析失败 |
| `threshold` | metric 形态必填 | 数值；单位**继承 metric 的单位** | 阈值单位与 metric 不一致（K vs ℃）：判据恒真或恒假 |
| `required` | 建议 | 缺省按 `false` 处理。硬门禁（守恒/有限性/物理域）必须 `true` | 守恒门禁漏写 `required`：只进 advisory，不拦 |
| `tol` | 可选 | `grid_independence` 用（缺省 0.01） | 写 0：schema 拒绝（`exclusiveMinimum: 0`） |
| `maxCrossings` | 可选 | `topology_readability` 用（缺省 12） | 写小数：schema 拒绝（integer） |

**`check` 与 `metric` 的关系（重要，别照字面理解成互斥）**：

```text
只有 check            → 内置结构化检查（no_nan_inf 不需要阈值）
只有 metric+op+threshold → 阈值比较
check + metric 同时写  → conservation_residual 用它指定"用哪条残差指标"
```

`examples/boiler-demo/domain.json` 里的 `energy_conserved` 就是第三种形态：
`{"check":"conservation_residual","metric":"能量残差","op":"<=","threshold":0.02}`。
所以 schema 要求的是"**至少一个**"，而不是"恰好一个"。

**`threshold` vs `value`**：`domain.json` 的 gates 用 `threshold`；
单独的判据文件（`gate-criteria.json`）与 `simuforge_gate` 的 `criteria` 用 `value`。
两处别混——照抄 demo 时最容易踩的就是这个。

### 守恒律怎么写才算"可判定"

| 不合格 | 合格（三要素齐：参考系 + 残差定义 + 阈值） |
|---|---|
| `"能量守恒"` | `conservation: ["energy"]` + 一条 `conservation_residual` 判据，`metric` 指向逐帧上报的残差指标，阈值写进 `threshold` |
| `"满足热力学第二定律"` | 写成可计算的判据：熵产 ≥ 0 / 效率 ≤ Carnot 上限，并给数值 |

残差必须在**同一离散精度**下累加，且**逐帧上报**，不能只在末帧算一次平均。

---

## 5 占位符约定（`<...>` 怎么读）

| 写法 | 替换成 | 注意 |
|---|---|---|
| `<your-domain>` | 领域 id，小写 kebab | 与目录名、`spec.domain`、`plant.domain` 一致 |
| `<state_var_1>` | 状态变量名 | 别用 `T1` 这种无单位线索的名字；`T.furnace` 更好 |
| `<output_var_1>` / `<bounded_metric>` | 求解器上报的输出量 | 必须真的逐帧上报，否则门禁 `unknown` |
| `<residual_metric>` | 守恒残差指标名 | 与求解器里累加残差的键同名 |
| `<conservation_gate_id>` / `<bounded_gate_id>` | 门禁 id | 建议 `energy_conserved` / `drum_reasonable` 这种自解释名字 |
| `<conservation_law>` | `energy` / `mass` / … | 用英文词，别写中文长句 |
| `<link_kind>` | 链路类型 | 与 `topology.edges[].kind` 同词表 |
| `1000000` 这类数字 | 你领域的物理边界 | **模板里的数字一律是占位**，别当成推荐值 |

三条硬纪律：
1. 模板里不写任何真实领域的阈值/设备名——所以你会看到 `1000000` 和 `<unit>`，那是故意的。
2. 改名要**一次改三处**：`domain.json` / 求解器 `metrics` 键 / 判据 `metric`（三层同名）。
3. `version` 在每轮改名后升一位；否则旧证据会被误认为适用于新契约。

---

## 6 校验与探针（可直接跑）

```bash
# ① 结构：JSON 能解析（Python 侧，任何机器都有）
py -3 -c "import json;json.load(open(r'domain.json',encoding='utf-8'));print('JSON OK')"

# ② 契约：过 draft-07 schema（node，零依赖写法见 schemas/ 同级的用法说明）
node -e "const fs=require('fs');const s=JSON.parse(fs.readFileSync('schemas/domain.schema.json','utf8'));const d=JSON.parse(fs.readFileSync('templates/domain.json','utf8'));console.log('parsed', Object.keys(d).length, 'top-level fields')"

# ③ 三层同名（必进 CI）：跑一次 run，取 metrics 键集合 M，取变量表 ∪ 门禁 metric 集合 D
#    断言 D \ M = ∅（声明了没上报）与 M \ D = ∅（上报了没声明，白名单例外须显式登记）
```

校验通过的判据不是"没报错"，而是：**`D \ M` 与 `M \ D` 双向为空**。

---

## 7 常见错误（照着排）

| 症状 | 根因 | 修法 |
|---|---|---|
| 门禁"通过"了但结果明显错了 | 指标名拼错，门禁找不到指标 = 没有违规 | 跑三层同名探针，双向差集必须为空 |
| 面板节点是空的 | `topology.nodes[].id` 与求解器 `nodes[]` 不一致 | 两边对齐，探针加一条集合相等断言 |
| 阈值改一处不生效 | 阈值同时写在求解器、UI、文档里 | 全部搬进 `gates[]`；求解器只上报不判定 |
| 换领域要改一堆组件 | 领域词汇泄漏进骨架 | 回落到本文件；骨架里 `grep` 不到设备名 |
| `param` 逐帧变化 | 它其实在被反演 | 单独声明为反演输出并给置信区间 |
| 单位差 273 / 4.19 / 1000 | `K`↔`℃`、`kcal/kg`↔`MJ/kg`、`mg/L`↔`kg/m³` 混用 | 契约里写死一种；换算只在入口做一次 |
| 两个场景结果完全一样 | 场景只是换了个随机种子 | 场景必须换工况，且告警落点互不相同 |
