# 信息图

本目录收两类图，都**自带 HTML 源 + PNG 发布件**，可直接贴进博客。

| 位置 | 图 | 说明 |
|---|---|---|
| [`solver-forge/`](solver-forge/) | 工业求解器研发方法论 4 张长图 | 工作流 / 仿真计算体系 / Skill 体系 / 锅炉案例（含自迭代自动截图） |
| [`rd_process_infographic.html`](rd_process_infographic.html) | 研究过程图（青霉素反应罐） | 单页 HTML，被 `docs/blog_outline_*.md` 与 `docs/r139_debt_ledger.md` 引用，故保留在本目录根 |

## solver-forge/ 四张图

| # | 文件 | 主题 | 画布（CSS） | PNG |
|---|---|---|---|---|
| 1 | `01-workflow.html` | 研发工作流：九阶段 / L1→L4 逼近 / 监察五指 / 三条合法终止 | 1440×2324 | `shots/01-workflow.png`（2880×4648） |
| 2 | `02-simulation-system.html` | 仿真计算体系：四层两链 / 帧结构 / S1–S6 门禁 / 13 分区 | 1440×2874 | `shots/02-simulation-system.png`（2880×5748） |
| 3 | `03-skill-system.html` | Skill 体系：三层加载 / 17 篇路由 / 6 个脚本 / 34 条自检 | 1440×2318 | `shots/03-skill-system.png`（2880×4636） |
| 4 | `04-case-boiler.html` | 成果案例：15 版迭代 / 证据链 / 自迭代七步与自动截图 | 1440×6529 | `shots/04-case-boiler.png`（2880×13059） |

- 本地预览：打开 `solver-forge/index.html`（缩略图索引）。
- 重新出图：`py -3 solver-forge/render.py 01-workflow.html 3400 2`（Chrome headless 截图 + 自动裁底 + 版面诊断）。
- 事实分级：①–③ 的结构与判据来自 [`../../solver-forge/`](../../solver-forge/) 的正文与自检；
  ④ 的数字与截图来自锅炉燃烧决策支持系统工程的运行产物，出处见 `solver-forge/README.md`。

> 第 4 张是长图（约 1:4.5）。若平台限制图片高度，在 `04-case-boiler.html` 的
> `<!-- 自迭代 -->` 与 `<!-- 过程与验证 -->` 之间切开成两张。
