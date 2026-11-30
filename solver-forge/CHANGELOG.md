# Changelog

本项目的版本按"技能契约"语义推进：**任何会改变调用方式、文件布局或门禁判据的改动都要升版**，
并在这里写清"为什么改、改了哪一层"。破坏性改动放在 `### Breaking`。

---

## [1.1.0] — 2026-11-30

产品化：**所有系统统一标识为 SimDex**，并给出可自动核对的品牌门。

### 新增

- `references/16-naming-and-branding.md`：命名规范（全称 / 短名 / `simdex-<slug>` / ASCII 回退）、
  logo 使用纪律、**八个必须出现的位置**、代码里只有一个落点（`BRAND` 常量）、迁移七步、反例清单。
- `scripts/check-branding.mjs`：只读扫描——logo 字节与 SHA256、`<title>` 是否带 SimDex、展开式是否出现、
  禁用拼法、`<img>` 的 `alt="SimDex"`、service 标识是否 `simdex-<slug>`；退出码 0/1/2，可直接进 CI。
- `templates/simdex-logo.jpg`：唯一合法素材（181×141，6,186 B，sha256 `56b51037…`），随包分发。
- `templates/service.mjs`：`BRAND` / `SYSTEM_NAME` / `BRAND_TITLE` / `LOGO_FILE` 常量；页面 `<title>` 用短名、
  页头 logo + 全称、favicon 指向 logo、`/simdex-logo.jpg` 静态路由；**logo 缺失时界面明示 "logo missing"**，
  不用文字 logotype 顶替。
- `templates/contract.ts`：品牌常量块（系统名/slug/全称/短名/logo），页面与报告从这里派生。
- `templates/panel.spec.json` 标题、`templates/goal-contract.yaml` 的 `system:` 段、
  `templates/handoff.md` 的 `system` 字段与品牌纪律、`examples/boiler-demo/README.md` 的示例标识。
- `SKILL.md` §11「命名与品牌」，并把品牌写进交付清单与 frontmatter description。
- `docs/00` 需求条目 **R7.1–R7.6**（四份输入文档没有这条，属于空白补齐）。
- `selftest` H 段：logo 字节/哈希、SKILL.md 是否教了命名、模板是否用品牌常量、
  **代码里不得出现禁用拼法**（markdown 除外——文档必须能引用错误拼法来禁止它）。

### 变更

- 参考文档数 16 → 17，模板数 14 → 15；`selftest` 断言 30 → 34。
- 服务骨架的 `SERVICE_NAME` 由 `simuforge-service-skeleton` 改为 `simdex-service-skeleton`（归口一致）。

### 兼容性

- 领域包、求解器 manifest、门禁判据、版本分区**全部不变**：品牌只影响展示层与归口标识。
- 已按旧骨架起的系统按 `references/16` §8 的七步改名；**改名时不要顺手改领域契约**（品牌是 L4，契约是 L1）。

---

## [1.0.0] — 2026-11-30

首个可安装版本。整合四份工程文档 + 一个真实成功案例 + DSH SimuForge 工作台的真实实现契约。

### 新增

**技能本体 `industrial-solver-forge`**

- `SKILL.md`：五条公理、十步路径、路由表（16 篇参考文档）、L1–L4 逼近阶梯一页、
  工作台对象与工具映射、三道硬门禁 + 四条反幻觉审查、最小动作集、12 条反模式、成熟度阶梯、交付清单摘要。
- `references/`（16 篇，约 4800 行）：
  - `00-quickstart` 30 分钟跑通最小闭环（含全部实测输出）
  - `01-mental-model` 四层两链、七不变式、三类失败模式、七公理
  - `02-solver-rd-workflow` 阶段 0–8、角色、监察五指、合法终止条件、看板字段
  - `03-small-data-first-principles` 可辨识性、智能分段、L1–L4、数值选型与退路、灰盒准入
  - `04-domain-contract` 领域包字段表、三层同名、守恒可判定化、场景集、移植序列
  - `05-solver-protocol` stdio-json-lines v1、错误码、子步 5% 规则、检查点、manifest、解释器坑
  - `06-gates-and-evidence` S1–S6、判据 schema、四桶判定、证据链五环、分区与 promote 八断言
  - `07-iteration-and-promote` 版本治理、迭代七步、三执行体、交接包、四档失败语义、回滚
  - `08-simulation-system` 帧、三类观测对象、三态解耦、三层信息架构、可信度、预测、决策、传输
  - `09-ui-and-layout` 布局变量、设计 token 三层、模块契约五要素、治理/配置视图、探针属性
  - `10-platform-pitfalls` Windows 六坑 + 协作三坑，每条"症状/根因/判据/修法/断言"
  - `11-multi-domain` 七问判别树、七个范式、九张领域卡片、移植序列
  - `12-agent-orchestration` 八角色、三小队、写作用域、防幻觉监察的可执行动作
  - `13-case-boiler` 锅炉燃烧决策支持系统解剖（含 15 张故障卡与"别抄什么"）
  - `14-antipatterns` 12 类失败模式 + 分阶段反模式 + 十条"看起来对其实错"
  - `15-checklists` 分阶段/分角色清单 + 43 条术语表 + 一页总卡

**可执行资产**

- `templates/`：领域包、manifest、node/python 求解器骨架、门禁判据、Panel Spec v2、Plant DSL v1、
  目标契约、Goal 交接包、领域契约 TS、单端口服务、Windows 隐藏启动器、CRLF 启动包装。
- `schemas/`：`domain` / `solver-manifest` / `gate-criteria` / `panel-spec` 四份 draft-07。
- `scripts/`：`probe-metrics`（三层同名探针）、`verify-determinism`（重放/续跑/时序三验）、
  `check-line-endings`（批处理换行预检）、`audit-formula`（公式-代码同名审计，明示能力边界）、
  `scaffold`（新领域脚手架，生成"故意傻"的求解器以先打通契约）。
- `examples/boiler-demo/`：3 节点集总热容链，真跑通——`simuforge_run` 产出
  `metricsHash sha256:bf9dfb74…`，同参两跑逐位一致，`simuforge_gate` 判 S5 `PASS`（5/5），
  `simuforge_batch` 三工况 `ok:3`。

**分发形态**

- 目录形态（推荐）：`scripts/install.ps1` 拷贝到 `~/.agents/skills/industrial-solver-forge`，
  前置校验 BOM / frontmatter / name 一致性，装完自带自检。
- bundle 形态：`package.json` + `cordis.patch.yml`（恰一行 insert）+ `lib/index.js`
  （`ctx.skills.registerProvider`，fail-loud，不静默消失）+ `locale` + `icon.svg`。
- `selftest/run-tests.mjs`：6 段断言（清单/正文完整性+死链检查/JSON 与 schema/注册形态/真实协议驱动/换行），
  含**变异检查**（故意坏掉的 SKILL.md 必须让 `apply()` 抛错）。

**文档**

- `docs/00-需求整合与解读.md`：四份输入文档的定位与互补关系、**5 处冲突的显式裁决**、
  **7 处空白的补法**、需求条目化 R1–R6、六个外延维度、案例反证、插件设计决策与自验收判据。

### 明确未做

- 未提供 promote / cancel / rollback 工具通道（人守门是架构级隔离）。
- 未内置 CasADi / CoolProp / Cantera 等科学计算库（改为"有库走库、无库走退路"两条路）。
- 未实现加密令牌门控（改为文件化审批 + 角色分离，并在文档里明示这是流程级而非密码学级）。

---

## 验证记录（1.0.0 发布前实测）

| 检查 | 结果 |
|---|---|
| `node selftest/run-tests.mjs` | **PASS** — 44 个文件，30 条断言全绿（含 A–G 七段） |
| 示例求解器过真机工作台 | `simuforge_run` → `run-boiler-demo-001`，`metricsHash sha256:bf9dfb7499030bacb4a1201aa39ac2234b3bd5ae5707b26d6d3e658641520301` |
| 确定性 | 同 spec 两跑 `metricsHash` 逐字相同；`verify-determinism.mjs` replay/resume/discipline 三段 PASS |
| 门禁 | `simuforge_gate` stage=S5 → `PASS`，5/5 判据通过，`metricsHash` 与 run 一致 |
| 工况矩阵 | `simuforge_batch` 3 工况 → `{"total":3,"ok":3,"failed":0}`，热功率 176 / 105.6 / 158.4 MW 对应三个 spec |
| 三层同名探针 | `probe-metrics.mjs` 对上述真实 run 目录 → PASS |
| Python 骨架 | `templates/solver.py`（纯 stdlib）经 `verify-determinism.mjs` → replay/resume/discipline 三段 PASS |
| 单端口服务骨架 | `templates/service.mjs` → `/api/health` 200 `ok:true`；无帧时 `/api/state` 返回显式 `FRAME_MISSING` 降级而不是 0；`/api/audit` 有 `service.start` 记录 |
| 模板结构规则 | `panel.spec.json` / `plant.json` / `domain.json` 过工作台的结构校验（slug、center 恰一个 process-flow、区域预算、link 端口必须已声明、scenario 非空 overrides） |
| 安装 | `scripts/install.ps1` → `~/.agents/skills/industrial-solver-forge`；安装副本与源 44 文件 SHA256 逐一相同；**会话技能目录当场出现** `industrial-solver-forge`，`skill` 工具可直接加载 |

未验证（如实声明）：bundle 形态在某个 profile 里的真实加载（需要完全退出应用后 `dsh plugin add`，本机未执行）；
`desktop` 这类由 Electron 独占的 profile 不接受 `--dump-config`，只能靠"新会话看目录"验证。

---

## 版本推进约定
| 变更 | 版本位 |
|---|---|
| 改门禁判据语义、协议字段、目录布局、安装方式 | **major** |
| 新增参考文档、模板、脚本、领域卡片 | minor |
| 措辞、示例数字、死链修复 | patch |

任何版本都不允许"就地改 `stable/`"：本仓库的 `assets/` 等价于技能正文的 stable 区，
改动一律通过新版本 + CHANGELOG 记录。
