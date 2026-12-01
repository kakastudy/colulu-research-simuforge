# 工业求解器锻造 · industrial-solver-forge

> **DSH Skill + 插件**：给工业求解器与仿真计算系统用的研发、验证、上线与版本迭代方法论。
> 跨领域可用：燃烧 / 化工 / 电力 / 水务 / 电池 / 结构 / 材料。
>
> 一句话：**先钉契约，再写物理，再用门禁证明，最后才让人放行。**

本目录是 [SimDex 系统仓库](../README.md) 的 **① 方法论资产**：
把"一个仿真/决策系统怎么被造出来、怎么被验收、怎么被迭代"沉淀成可安装的东西。
两个可复核的案例在 [`../Demo/`](../Demo/)：研究型（青霉素反应罐）与成果型（锅炉燃烧决策支持系统）。

---

## 1. 它解决什么问题

| 失败模式 | 典型症状 | 本资产的对策 |
|---|---|---|
| **数值不可信** | 曲线好看但守恒破了；外推发散；换段数据就崩 | 分级门禁 + 硬约束一票否决 + 相对基准不退化 |
| **看不见** | 事故后才发现中间量早跑飞；告警与正常态长得一样 | 帧结构 + 三层信息架构 + 过程量留痕 |
| **说不清** | "谁改的、依据哪次运行、通过没通过"答不上来 | 内容寻址证据链 + 只增不改 + append-only 审计 |

外加两类 Agent 特有失效：**早停幻觉**（"趋势基本一致"就宣布收敛）与**越权晋级**（自己把候选版 promote 上线）。

## 2. 内容

| 资产 | 规模 | 说明 |
|---|---|---|
| `assets/industrial-solver-forge/SKILL.md` | 244 行 | 入口：五公理 / 十步路径 / 路由表 / L1–L4 阶梯 / 硬门禁 / 反模式 / SimDex 命名 |
| `assets/industrial-solver-forge/references/` | **17 篇 · 4903 行** | 深水区，按需读 |
| `assets/industrial-solver-forge/templates/` | 15 个 | 领域包 / manifest / 求解器(node+python) / 门禁判据 / Panel Spec / Plant DSL / 目标契约 / 交接包 / 单端口服务 / 隐藏启动器 / 品牌素材 |
| `assets/industrial-solver-forge/schemas/` | 4 份 | domain / solver-manifest / gate-criteria / panel-spec（draft-07） |
| `assets/industrial-solver-forge/scripts/` | 6 个 | 三层同名探针 / 确定性三验 / 换行预检 / 公式-代码同名审计 / SimDex 品牌核对 / 领域脚手架 |
| `assets/industrial-solver-forge/examples/boiler-demo/` | 1 套 | 真跑通的最小系统（`metricsHash` 已产出，门禁 S5 PASS） |
| `selftest/run-tests.mjs` | 34 条断言 | A–H 段离线自检，含**变异检查**（坏掉的 SKILL.md 必须 fail loud） |
| `docs/` | 2 篇 | 需求整合与解读（5 处冲突裁决 / 7 处空白补法）、案例锚点（文件:行坐标） |

**参考文档路由**（节选，完整表在 `SKILL.md` §3）：

| 编号 | 篇名 | 什么时候读 |
|---|---|---|
| 00 | quickstart | 30 分钟跑通最小闭环 |
| 02 | solver-rd-workflow | 排研发计划、定阶段与门禁 |
| 03 | small-data-first-principles | 数据很少、参数辨不出来、该升哪一阶 |
| 05 | solver-protocol | 写求解器、协议报错、重放不一致 |
| 06 | gates-and-evidence | 过门禁、追证据、被 `gate_evidence_mismatch` 拦 |
| 10 | platform-pitfalls | 黑窗 / 批处理 255 / 端口写死 / 产物陈旧 |
| 11 | multi-domain | 换行业（七问判别树 + 九张领域卡片） |
| 13 | case-boiler | 一个完整成功案例（15 版迭代 + 15 张故障卡） |
| 16 | naming-and-branding | SimDex 命名与 logo 规范 |

## 3. 安装

### A. 目录形态（推荐：零 JS、零重启、可逆）

```powershell
powershell -File scripts/install.ps1            # → ~/.agents/skills/industrial-solver-forge
powershell -File scripts/install.ps1 -Force     # 更新
powershell -File scripts/uninstall.ps1          # 卸载（先核对 SKILL.md 的 name 再删）
```

DSH 的文件系统技能提供者会自动发现 `~/.agents/skills/<name>/SKILL.md`；
装完**新开一个会话**，技能目录里出现 `industrial-solver-forge` 即可用 `/industrial-solver-forge` 触发。

### B. bundle 形态（注册进 profile，所有模式可见）

```powershell
# 先完全退出 DSH 应用（profile 被 Electron 独占）
dsh plugin --profile <profile> add "link:<本仓库绝对路径>/solver-forge"
```

`package.json` + `cordis.patch.yml`（恰一行 insert）+ `lib/index.js`（`ctx.skills.registerProvider`，**fail-loud**）
就是为这条路准备的。注意：`desktop` 这类由 Electron 管理的 profile 不接受 `--dump-config`，
验证要靠"新开会话看技能目录"。

### C. 手工

把 `assets/industrial-solver-forge/` 整个目录拷到任意技能根（`~/.agents/skills/`、`~/.dsh/skills/`、项目内 `.agents/skills/`）。
frontmatter 必须：`name` 与目录同名、无 BOM、首行 `---`。

## 4. 验证

```powershell
node selftest/run-tests.mjs              # 34 条断言
node selftest/run-tests.mjs --verbose
```

它证明七件事（并明确声明**不**证明"插件在某个 profile 里加载成功"）：

| 段 | 断言 |
|---|---|
| A | 包清单 / bundle patch（恰一条 insert、行名等于包名）/ locale 三者一致 |
| B | `SKILL.md` 无 BOM、frontmatter 合法、17 篇齐全、**markdown 死链为 0**、每篇都被入口路由到 |
| C | 所有 JSON 可解析；四份 schema 是 draft-07；示例自洽 |
| D | provider 注册恰好一个、`list()` 形态正确、`get()` 去 frontmatter、**坏 SKILL.md 必须抛错** |
| E | 真起子进程跑示例求解器：五操作、有限性、守恒、双跑逐位一致、续跑等价、非法时序被拒 |
| F | 所有 `.cmd/.bat/.vbs` 是 CRLF |
| G | 模板过工作台结构规则（center 恰一个 process-flow、link 端口必须已声明…） |
| H | SimDex logo 字节+哈希、命名教学完整、代码无禁用拼法 |

结果：**48 个文件 · 34 条断言全绿**。

## 5. 设计公理（不可交易）

1. **契约先行** —— 没有 `domain.json` 不写第一行求解器代码。
2. **证据哈希** —— 任何"通过"必须能指到 `runId + metricsHash + gateId`；指不到 = 未通过。
3. **硬约束不可交易** —— 守恒 / 热力学 / 有限性 / 物理域是一票否决，不许为压 RMSE 调阈值。
4. **人守门** —— promote 只能人工会话发起；Agent 只生产候选、跑门禁、提名。
5. **失败可读** —— 拒绝要带"哪条判据、差多少、下一步做什么"。

## 6. 明确的非目标

| 不做 | 原因 |
|---|---|
| 不内置 CasADi / CoolProp / Cantera | 本机未必装得上；改为"有库走库、无库走纯 stdlib/numpy 退路"，并在骨架里标降级点 |
| 不伪造加密令牌 | 门控是**文件化审批 + 角色分离**，文档里明说是流程级而非密码学级 |
| 不提供 promote / cancel / rollback | 人守门是架构级隔离；给了通道，证据链就失效 |
| 不发明第五种状态 | done / needs-review / failed / degraded 四档够用 |
| 不写死任何领域阈值 | 阈值属于领域实例，只在示例/模板里以 EXAMPLE 身份出现 |

## 7. 许可

MIT，见 [LICENSE](LICENSE)。本目录单独授权，不改变上级仓库研究主线代码的许可状态（保留所有权利）。
