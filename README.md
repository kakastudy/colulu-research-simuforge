# SimuForge · 青霉素反应罐 AI 原生仿真计算系统

一个可复核、可复现的化工过程仿真技术栈：**58 个底层算子 → 33 维机理求解器 → 两代仿真计算平台**，全部由一个受约束的 AI Agent 研发闭环产出，数值结果由固定判据验收。

本仓库回答一个问题：**AI Agent 能不能把仿真算子推到「可验收」，而不只是「能跑」？**

---

## 0. 仓库地图

本仓库分三个分区，互不干扰，各有自己的入口：

| 分区 | 内容 | 入口 | 一句话 |
|---|---|---|---|
| **① 研究主线** | 算子 → 求解器 → 平台（本仓库的主体代码与数据） | 本 README §1–§6 | 青霉素反应罐的 58/33/两代平台，可跑、可验、可复现 |
| **② 方法论资产** | 工业求解器研发 **插件 + Skill**（SimDex 体系）与研究同源，但可独立安装到任意 DSH 环境 | [`solver-forge/`](solver-forge/README.md) | 把"这次怎么做的"沉淀成下一次能直接用的东西 |
| **③ 文档与发布物** | 博客长文、方法论信息图、逐轮研发报告 | [`docs/`](docs/) | 给人读的材料，与代码分离 |

```
SimuForge/
├── candidate/ data/ knowledge/ operator_kit/ paper/ platform/ platform_v2/ tools/   ← ① 研究主线（根路径契约，见 §9）
├── ENGINE_CONTRACT.md  state.yaml  GOAL.md  PROBLEM.md  glossary.yaml               ← ① 治理层（契约/状态/目标/口径）
├── solver-forge/                                                                    ← ② 插件 + Skill
│   ├── assets/industrial-solver-forge/     技能正文（SKILL.md · references 17 篇 · templates 15 · schemas 4 · scripts 6 · examples）
│   ├── lib/ cordis.patch.yml package.json  DSH bundle 形态（注册一个技能 provider）
│   ├── scripts/install.ps1                目录形态安装（拷贝到 ~/.agents/skills/）
│   ├── selftest/run-tests.mjs             34 条离线断言（A–H 段）
│   └── docs/                              需求整合与解读 · 案例锚点
└── docs/                                                                            ← ③ 文档与发布物
    ├── blog/                    5 篇博客长文（md/html）+ 插图 assets/
    ├── infographics/            信息图：solver-forge/{4 张长图} · rd_process_infographic.html
    └── r*.md 等                 逐轮研发报告 / 验收签核 / 债务台账 / 路线图
```

---

## 1. 三层结构

```
            ┌──────────────────────────────────────────────┐
            │  平台层   platform/ (v1) · platform_v2/ (v2)  │
            │  参数覆盖 · 工况扫描 · 批次回放 · 异步队列      │
            └───────────────────┬──────────────────────────┘
                                │  调用
            ┌───────────────────▼──────────────────────────┐
            │  求解器层 candidate/indpensim/v0.1/           │
            │  33 状态 · 105 参数 · 26 输入 · BDF 刚性积分   │
            └───────────────────┬──────────────────────────┘
                                │  调用
            ┌───────────────────▼──────────────────────────┐
            │  算子层   operator_kit/ (penops)              │
            │  58 底层算子 · 18 高层能力 · 21 MCP 工具       │
            └───────────────────┬──────────────────────────┘
                                │  读取
                        data/processed/  100 个生产批次的加工数据
```

三层之间只通过显式契约通信：算子不复制求解器实现（全部现场 import），平台不写回引擎参数，任何新能力默认关闭。

## 2. 指标

| 层 | 指标 | 数值 |
|---|---|---|
| 算子 | 底层算子 / 高层能力 / MCP 工具 | 58 / 18 / 21 |
| 算子 | 自检（真实调用而非静态扫描） | 29 / 29 通过 |
| 求解器 | 状态量 / 参数 / 外源输入 | 33 / 105 / 26 |
| 求解器 | 86 批产量相对误差 RMSE | **2.3448%** |
| 求解器 | 落在 ±5% 验收带的批次 | **86 / 86** |
| 求解器 | 最大单批误差 | 4.83% |
| 平台 v1 | 六视图闸门 | 25 / 25 |
| 平台 v2 | 快速闸门（真实起服务 + 真实仿真） | 18 / 18 |
| 平台 v2 | 可调参数 / 输出通道 / 原生时间分辨率 | 97 / 40 / 0.2 h |

## 3. 目录（研究主线）

```
candidate/indpensim/v0.1/     机理求解器
  model.py                    33 维 ODE 右端项（逐项对照 MATLAB 参考实现）
  params.py                   105 参数、批次级随机参数注入
  integrators.py              BDF / Radau 封装（rtol=1e-3, atol=1e-6, max_step=0.01 h）
  simulate.py                 单批仿真 CLI
  golden_params.py            冻结的黄金参数集（只读）
  validate.py                 验收判据：±5% 产量带 + 五通道健康分级
  observe.py / soft_sensing.py    B 档观测器（软测量）
  optimize.py                 C 档反设计
  identifiability.py          结构可辨识性分析
  conservation.py             守恒量校验（C/H/O/N 元素平衡）

operator_kit/                 penops：算子封装层
  penops/                     L1 可调用 SDK（import penops 即可用）
  penops_mcp/                 L2 MCP 协议适配（stdio JSON-RPC）
  manifest.json               算子清单（自动生成 + 真实调用验证）
  QUICKSTART.py               可运行的使用说明
  tools/verify_kit.py         全量自检

platform/                     仿真计算平台 v1（冻结基线，端口 8770）
platform_v2/                  仿真计算平台 v2（端口 8772）
  engine_api.py               引擎适配与通道映射
  param_catalog.py            97 参数目录
  scan.py                     二维参数扫描
  job_queue.py                异步作业队列
  index.html / app_v2.js      前端

tools/                        研发与验收脚本（回归、闸门、出图、截图）
data/processed/               100 批加工数据 + 清单 + 黄金集
docs/blog/                    公开文章（md / html）与插图 assets/
docs/infographics/            信息图（方法论长图 / 研发过程图）
paper/figures/                方法学插图
```

## 4. 快速开始

环境：CPython 3.10（`numpy<2` 是硬约束，`np.trapz` 在 numpy 2.x 已移除）。

```bash
pip install -r requirements.txt
```

**跑一次单批仿真**（约 20–60 s）：

```bash
python candidate/indpensim/v0.1/simulate.py --batch 11 --out out.json
```

**算子包自检**：

```bash
python operator_kit/QUICKSTART.py             # L1 轻调用 + L2 自检
python operator_kit/QUICKSTART.py --simulate  # 额外跑一次真实仿真
```

**起平台**：

```bash
python platform_v2/serve_v2.py     # http://127.0.0.1:8772
python platform/serve.py           # http://127.0.0.1:8770（v1 冻结基线）
```

**跑测试**：

```bash
python -m pytest -q
```

**装求解器研发 Skill**（与上面的仿真环境完全无关，见 §7）：

```powershell
powershell -File solver-forge/scripts/install.ps1        # → ~/.agents/skills/industrial-solver-forge
node solver-forge/selftest/run-tests.mjs                 # 34 条断言
```

## 5. 数据与基准

- **来源**：IndPenSim 青霉素补料分批发酵仿真数据集，100 个生产批次（Goldrick et al., 2015）。本仓库只包含加工后的 CSV，原始 MATLAB 源码与导出文件不入库。
- **规模**：单批 167–290 h，在线通道 0.2 h 采样，离线化验 12 h 采样并滞后 4 h，37 个通道。
- **为什么要加工**：原始导出存在表头错位 2 列、离线通道 98.2% 为空、批次间参数随机等问题。加工口径写在 `data/processed/batches_manifest.csv` 与 `golden_set.json` 中。
- **扰动与故障**：8 路低通滤波随机扰动作用于生长、产物、底物、油、酸碱、前体、冷却水温与进气氧；另含 8 类故障注入。
- **基准选择理由**：参考实现是**可执行代码**而不是论文方程——论文给方程形态，代码给口径（单位、时序、控制回路、随机数位置）。代价是 MATLAB 随机数不可逐位复现，因此本项目以「参数分布 + 轨迹对齐」而非逐位复现作为对齐目标。

## 6. 复现边界（重要）

这些是实测结论，不是免责声明：

1. **2.3448% 是重建一致性，不是前瞻预测能力。** 每个批次使用各自的标定参数；留出批次的前瞻迁移中位误差是 97.47%，20 批里只有 1 批进入 ±5%。
2. **参数可行域很窄。** C 档反设计的 12 批口径可以 12/12 落进 ±5%，但进料速率可行域只有 ±1% 量级；要补齐 60–120 h 的产量缺口需要 ±30%~±80% 的调整，差约 30 倍。
3. **闭环数据同化不成立。** 在 86 批上表现为可用，换到留出批次只剩 6/86。
4. **部分结构不可辨识。** 菌丝区相关参数与 P/PAA 通道在现有观测下判定为 `NOT_IDENTIFIABLE`，不是精度不足而是结构上无法确定。
5. **单案例、有界条件。** 全部结论限于本案例与本数据集，不主张跨工艺泛化。

## 7. 方法论资产：求解器研发插件 + Skill

研究做到"能验收"靠的是一套流程与判据。这套东西被抽出来做成了可安装的资产，放在 [`solver-forge/`](solver-forge/README.md)：

| 资产 | 内容 |
|---|---|
| **Skill**（技能正文） | `SKILL.md`（五公理 / 十步路径 / 路由表）+ **17 篇深水区**（工作流、小样本机理、领域包契约、stdio-json-lines 协议、S1–S6 门禁与证据链、迭代与 promote、帧与三层信息架构、UI 布局、Windows 受管启动六坑、多领域判别树、Agent 编排、案例解剖、反模式、交付清单、SimDex 命名） |
| **可复制骨架** | 15 个模板：领域包 / manifest / 求解器（node+python）/ 门禁判据 / Panel Spec / Plant DSL / 目标契约 / 交接包 / 单端口服务 / 隐藏启动器 / 品牌素材 |
| **可执行门** | 6 个脚本：三层同名探针、确定性三验（重放/续跑/时序）、批处理换行预检、公式-代码同名审计、SimDex 品牌核对、领域脚手架 |
| **可对照示例** | `examples/boiler-demo/`：一个真跑通的最小系统（出过 `metricsHash`、门禁 S5 PASS） |
| **自检** | `node selftest/run-tests.mjs` → **34 条断言，A–H 段全绿** |

两种安装形态（同一份正文）：

```powershell
# ① 目录形态（推荐：零 JS、零重启、可逆）
powershell -File solver-forge/scripts/install.ps1
# ② bundle 形态（注册进 DSH profile；需先完全退出应用）
dsh plugin --profile <profile> add "link:<本仓库绝对路径>/solver-forge"
```

它连同三张方法论长图一起构成"研究 → 方法论 → 产品"的链条：
`docs/infographics/solver-forge/`（工作流 / 仿真计算体系 / Skill 体系 / 燃气案例）。

## 8. 文档与发布物

| 位置 | 内容 |
|---|---|
| [`docs/blog/`](docs/blog/) | 5 篇博客：《AI Agent 原生仿真计算系统之路》公开版 md/html、《研发过程记录》、单页信息图 html，插图在 `docs/blog/assets/` |
| [`docs/infographics/`](docs/infographics/) | 信息图：`solver-forge/`（4 张方法论/成果长图，含 2 倍像素 PNG）与 `rd_process_infographic.html`（研究过程图） |
| `docs/r*.md` | 逐轮研发报告、债务台账、验收签核、回溯核查（R131–R168） |
| `docs/roadmap_next.md` · `docs/deepening_plan.md` | 路线图与深化计划 |
| `docs/01_设计讨论_*.md` | 设计讨论原始记录 |

## 9. 路径契约：为什么研究目录留在根

分类放在本仓库是**加法**，不是搬迁。原因是代码里有一条成文的根路径契约：

```text
platform/serve.py:48   sys.path.insert(0, os.path.join(ROOT, "candidate", "indpensim", "v0.1"))
candidate/…/mcp_server.py:35   os.chdir(_ROOT)          # 数据路径以项目根为基准（data/processed/…）
tools/r16*.py          ROOT / "ENGINE_CONTRACT.md" · ROOT / "state.yaml"
tools/…（200+ 脚本）    os.path.join(ROOT, "candidate" | "tools" | "data")
```

也就是说 `ENGINE_CONTRACT.md`、`state.yaml`、`candidate/`、`data/`、`tools/` **必须在仓库根**，
把 `candidate/` 搬进 `research/` 会让平台、MCP 服务、治理脚本与 pytest 同时失效——
而这套仓库的全部价值恰恰是"可复现"。

所以分类落在**不参与代码路径**的部分：

- 博客与信息图 → `docs/blog/`、`docs/infographics/`
- 方法论资产 → `solver-forge/`
- 研究主线保持原位，由本 README 的 §0 地图与 §3 目录承担导航

判据很简单：**任何一次搬迁，都必须能用一条命令证明"搬完还能跑"**。这次只搬了不参与 `import`、
不参与 `ROOT` 拼接的发布物；`node solver-forge/selftest/run-tests.mjs` 与 `python -m pytest -q`
在搬迁后仍然可用。

## 10. 许可

- **研究主线代码**（`candidate/ operator_kit/ platform/ platform_v2/ tools/` 等）：暂未声明开源许可证（默认保留所有权利）。若需复用请先联系作者。
- **方法论资产**（`solver-forge/`）：MIT，见 [`solver-forge/LICENSE`](solver-forge/LICENSE)。子目录单独授权，不改变研究主线的许可状态。
- **数据**：加工数据派生自 IndPenSim，原始数据集版权归原作者，使用请遵循其许可并引用：

> Goldrick, S., Ştefan, A., Lovett, D., Montague, G., Lennox, B. (2015). The development of an industrial-scale fed-batch fermentation simulation. *Journal of Biotechnology*, 193, 70–82.

## 11. 相关文章与图

- 《AI Agent 原生仿真计算系统之路：以青霉素反应罐算子/求解器/仿真计算平台研发为例》— [`docs/blog/blog_ai_agent_sim_stack_public_20261109.md`](docs/blog/blog_ai_agent_sim_stack_public_20261109.md)
- 工业求解器研发方法论四图 — [`docs/infographics/solver-forge/`](docs/infographics/solver-forge/)（工作流 / 仿真计算体系 / Skill 体系 / 锅炉案例）
- 研究过程图 — [`docs/infographics/rd_process_infographic.html`](docs/infographics/rd_process_infographic.html)

> **插图说明（已知边界）**：博客正文里有一部分图指向 `paper/figures/`（仓库内，57 张，路径已按 `docs/blog/` 的位置重锚为 `../../paper/figures/`），
> 另一部分指向 `runs/`、`docs/promo/`、`docs/screenshots/` —— 这三个目录被 `.gitignore` 排除（本地生成物 / 投稿用大图），
> 仓库内不含这些 PNG。需要重现时：`python tools/report/make_figures.py`（图件）、平台截图脚本见 `docs/r167_platform_screen_check.md`。
