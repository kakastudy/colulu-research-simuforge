<div align="center">

<img src="docs/infographics/assets/simdex-logo.jpg" alt="SimDex" height="96">

# SimDex 系统仓库

**SimDex：Simulation & Intelligent Model-based Decision EXecution**

一套把"仿真算得出来"推到"结果可以被验收、被追溯、被迭代"的工程范式 —— 以及它的可安装资产与两个真实 Demo。

</div>

---

## 这个仓库是什么

工业仿真与决策系统最常见的三种死法：**数值不可信**（曲线好看但守恒破了）、**看不见**（事故后才发现中间量早跑飞）、
**说不清**（谁改的、依据哪次运行、通没通过，答不上来）。

SimDex 的做法是把这三件事变成**结构**，而不是约定：

| 主张 | 落地成什么 |
|---|---|
| **契约先行** | 领域包（变量 / 单位 / 守恒 / 拓扑 / 门禁）是唯一真相；没有契约不写第一行求解器代码 |
| **证据哈希** | 任何"通过"都能指到 `runId + metricsHash + gateId`；指不到 = 未通过 |
| **硬约束不可交易** | 守恒 / 热力学 / 有限性 / 物理域一票否决，不许为压 RMSE 调阈值 |
| **人守门** | promote 只能人工会话发起；Agent 只生产候选、跑门禁、提名 |
| **失败可读** | 拒绝要带"哪条判据、差多少、下一步做什么" |

本仓库把这套范式拆成三块：**可安装的方法论资产**（`skill/`）、**两个可复核的 Demo**（`Demo/`）、**可发布的信息图**（`docs/`）。

---

## 仓库地图

```
SimDex/
├── skill/                     ① 方法论资产：DSH Skill + 插件（装一次，长期用）
│   ├── assets/industrial-solver-forge/     SKILL.md + 17 篇 references + 15 模板 + 4 schema + 6 脚本 + 示例
│   ├── lib/ cordis.patch.yml package.json  bundle 形态（注册一个技能 provider）
│   ├── scripts/install.ps1 | uninstall.ps1 目录形态安装（→ ~/.agents/skills/）
│   ├── selftest/run-tests.mjs              34 条离线断言（A–H 段）
│   ├── docs/                               需求整合与解读 · 案例锚点
│   └── README.md
│
├── Demo/                      ② 两个案例：一个研究型，一个成果型
│   ├── penicillin/              研究型：58 算子 → 33 维求解器 → 两代平台（含逐轮治理台账）
│   └── boiler/                 成果型：锅炉燃烧决策支持系统（含自迭代全流程与截图）
│
├── docs/                      ③ 可发布物
│   └── infographics/            方法论三张长图（HTML 源 + 2×PNG + 重出图脚本）
│
├── .gitattributes             脚本类文件强制 CRLF（cmd.exe 会以 255 退出）
└── .gitignore
```

---

## ① skill/ —— 方法论资产

一个可安装到 DSH（DeepSeek Harness）的技能与插件：**17 篇深水区 + 15 个可复制骨架 + 4 份 schema + 6 个可执行门 + 34 条自检**。

| 装法 | 命令 | 代价 |
|---|---|---|
| **目录形态**（推荐） | `powershell -File skill/scripts/install.ps1` | 零 JS、零重启、可逆（拷到 `~/.agents/skills/`） |
| **bundle 形态** | `dsh plugin --profile <profile> add "link:<绝对路径>/skill"` | 需先完全退出应用；注册进 profile 组合，所有模式可见 |

验证：`node skill/selftest/run-tests.mjs` → **48 文件 / 34 条断言 PASS**。

六个可执行的"门"（都是脚本，不是口号）：三层同名探针 · 确定性三验（重放/续跑/时序）· 批处理换行预检 ·
公式-代码同名审计 · SimDex 品牌核对 · 领域脚手架。

---

## ② Demo/ —— 两个案例，两种证据

| | [`Demo/penicillin/`](Demo/penicillin/) | [`Demo/boiler/`](Demo/boiler/) |
|---|---|---|
| 类型 | **研究型**：从算子到平台的全链条 | **成果型**：求解器 + 决策系统 + 自迭代 |
| 命题 | AI Agent 能否把仿真算子推到"可验收" | 一个已上线系统凭什么被相信 |
| 规模 | 58 算子 / 33 维求解器 / 两代平台 · 100 生产批次 | 15 候选 + 2 稳定版本 · 89 项帧指标 |
| 关键证据 | 86 批产量 RMSE **2.3448%**，**86/86** 落在 ±5%；算子自检 29/29 | 质量残差 **1.33e-16**、能量 **3.85e-16**；S6 PASS `sha256:513ba8a0…`；6 场景 6/6；11 规则 **0 误报** |
| 治理 | 逐轮报告 R131–R168 + `ENGINE_CONTRACT.md` + `state.yaml` | `gateEvidence` → `promoted.json` → 审计行 `actor:"user"` |
| 诚实边界 | 2.3448% 是重建一致性，不是前瞻预测（留出批次中位误差 97.47%） | 5 项未达初始阈值，用噪声底证据修订并写进报告；排放通道判"信息极限" |

两个 Demo 都是**可跑**的（各自 README 里说明在哪个目录执行）：

```bash
cd Demo/penicillin && python -m pytest -q          # 33 个用例
cd Demo/penicillin && python platform_v2/serve_v2.py   # http://127.0.0.1:8772
```

> 路径契约：`Demo/penicillin/` 内的 200+ 脚本以"该目录 = 项目根"计算路径（`ROOT/"candidate"`、`os.chdir(_ROOT)`）。
> 整棵树搬迁后相对关系不变，因此**请在 `Demo/penicillin/` 内执行**，不要从仓库根直接跑。

---

## ③ docs/ —— 可发布物

| 位置 | 内容 |
|---|---|
| [`docs/infographics/`](docs/infographics/) | 三张方法论长图（工作流 / 仿真计算体系 / Skill 体系），HTML 源 + 2×PNG + `render.py`（Chrome headless + 自动裁底 + 版面诊断） |
| [`Demo/boiler/infographic.png`](Demo/boiler/infographic.png) | 第四张：案例成果长图（2880×13059） |

---

## 命名与品牌

每个 SimDex 系统只有一个写法：

```text
全称  SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>
短名  SimDex · <系统名称>            ← 页面 title / 页签 / 卡片 / 会话标题
标识  simdex-<domain-slug>          ← URL / service id / 审计 ref / 工作台记录 id
logo  simdex-logo.jpg                ← 181×141，6,186 B，sha256 56b51037…
```

`Simdex` / `SIMDEX` / `SimDex AI` 等变体不合规；版本号不进名字。
核对脚本：`node skill/assets/industrial-solver-forge/scripts/check-branding.mjs <项目目录> --slug simdex-<domain>`。

---

## 许可（分治）

| 范围 | 许可 |
|---|---|
| `skill/` | **MIT**（见 [`skill/LICENSE`](skill/LICENSE)） |
| `docs/` | 随仓库，署名即可引用 |
| `Demo/penicillin/` | 暂未声明开源许可证（默认保留所有权利），复用请先联系作者；数据派生自 IndPenSim，版权归原作者 |
| `Demo/boiler/` | 案例材料与截图，仅用于说明方法；具体项目参数与阈值不构成交付 |

---

## 引用

- 青霉素 Demo 的数据基准：Goldrick, S., Ştefan, A., Lovett, D., Montague, G., Lennox, B. (2015). *The development of an industrial-scale fed-batch fermentation simulation*. Journal of Biotechnology, 193, 70–82.
- 方法论正文：[`skill/assets/industrial-solver-forge/SKILL.md`](skill/assets/industrial-solver-forge/SKILL.md)
- 需求整合与冲突裁决：[`skill/docs/00-需求整合与解读.md`](skill/docs/00-需求整合与解读.md)
