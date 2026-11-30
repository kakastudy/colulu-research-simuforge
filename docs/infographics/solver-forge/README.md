# SimDex 体系 · 博客信息图（4 张）

四张**可独立发布**的长图，对应的 HTML 是可编辑源文件。发博客用 `shots/*.png`。

| # | 文件 | 主题 | 尺寸（CSS px） | PNG |
|---|---|---|---|---|
| 1 | `01-workflow.html` | **工业求解器研发工作流**：九阶段 / L1–L4 逼近 / 监察五指 / 三条合法终止 | 1440×2324 | `shots/01-workflow.png` · 2880×4648 · ~1.2 MB |
| 2 | `02-simulation-system.html` | **仿真计算体系**：四层两链 / 帧结构 / S1–S6 门禁 / 13 分区 / 工具面 | 1440×2874 | `shots/02-simulation-system.png` · 2880×5748 · ~1.5 MB |
| 3 | `03-skill-system.html` | **Skill 体系**：三层加载 / 17 篇路由 / 6 个脚本 / 34 条自检 / 双形态分发 | 1440×2318 | `shots/03-skill-system.png` · 2880×4636 · ~1.2 MB |
| 4 | `04-case-boiler.html` | **成果案例**：锅炉燃烧决策支持系统（含**自迭代**全流程自动截图） | 1440×6529 | `shots/04-case-boiler.png` · 2880×13059 · ~4.2 MB |

> 第 4 张是长图（约 1:4.5），适合"成果篇"单独发一篇；若平台限制图片高度，
> 可在 `04-case-boiler.html` 的 `<!-- 自迭代 -->` 与 `<!-- 过程与验证 -->` 之间切开成两张。

![workflow](shots/01-workflow.png)
![system](shots/02-simulation-system.png)
![skill](shots/03-skill-system.png)
![case](shots/04-case-boiler.png)

---

## 事实分级（发博客前请保留这一段）

三张方法论图（1–3）的**结构、字段名、判据、阈值语义**都来自仓库本体，可逐条核对：

- `assets/industrial-solver-forge/SKILL.md`、`references/02`、`03`、`06`、`08`、`16`
- `selftest/run-tests.mjs`（34 条断言，A–H 段）
- 工作台实现契约：工具名、分区、字段、错误码均与 DSH SimuForge 源码一致

第 4 张（案例）里的每个数字都来自该工程的产物与报告，不是估算：

| 图上的数字 | 出处 |
|---|---|
| 15 候选 / 2 stable 版本 | `.simuforge/candidate/boiler-reactor/0.1.0…0.15.0`、`stable/0.2.0`、`0.3.0` |
| 89 项帧指标、11 通道噪声尺度 | `decision-service.mjs` 帧结构 + `params.json` |
| RMSE 5.64 → 3.09（主蒸汽流量） | `验证报告-boiler-reactor-0.1.0.md`、`验证报告-0.2.0-下一阶段.md` |
| 质量残差 1.33e-16 / 能量 3.85e-16 | `runs/batch-mwwv9pb8-00/metrics.json` |
| S6 PASS · `sha256:513ba8a0…219d42` | `candidate/boiler-reactor/0.3.0/manifest.gated.json` |
| 6 场景 6/6、11 条规则、0 误报 0 漏报 | `verify_hotspots.mjs`、`plan.json`、`backtest_report.json` |
| 5 项未达初始阈值与修订依据 | `最终验证测试报告.md:47-63` |
| 15 张故障卡 | `修复报告-工作台启动与无CMD窗.md` 等 |

案例的截图是**该工程自带验收脚本自动抓取的原件**（`verify_*.mjs`），本目录只做了重命名：

```
assets/iterate.png              ← ui-09-engine-iterate.png        迭代控制台
assets/iterate-v2.png           ← ui-22-iterate-ui-v2.png         迭代界面 v2
assets/substrate.png            ← ui-23-substrate-pick.png        执行体选择
assets/goal-session.png         ← ui-18-goal-session-ui.png       Goal 会话
assets/acceptance.png           ← ui-16-iteration-acceptance.png  迭代验收
assets/versions.png             ← ui-08-engine-versions.png       版本管理
assets/prod.png                 ← ui-19-prod-running.png          生产运行
assets/cfd.png                  ← ui-04-cfd-heatmap.png           CFD 热力图
assets/verification-*.png       ← 验证结果可视化*.png                验证总览 / 四类指标
```

---

## 重新生成

```powershell
# 1) 改文案：直接编辑 *.html（每页内联 CSS，可单文件分发）
# 2) 出图：Chrome headless 截图 + 自动裁掉底部空白 + 打印版面诊断
py -3 render.py 01-workflow.html 3400 2
```

脚本会做三件事：以 1440 宽、2 倍像素密度截图；裁掉底部纯白区域；打印
**左右边缘墨迹**（>15% 说明水平溢出）与**每 1/12 图高的墨迹分布**（看出来有没有大片空白或被截断）。

页高参考（窗口高度要给足，否则会截断）：

| 页 | 建议 window 高度 |
|---|---|
| 01 | 3400 |
| 02 | 4200 |
| 03 | 3800 |
| 04 | 9600 |

> 第 4 张若只给 6400 会正好截掉最后约 90 px（页脚）。判断方法：裁切后最后一段墨迹不是 0 就是被截断了。

## 品牌

所有图统一使用 `assets/simdex-logo.jpg`（181×141，6,186 B，sha256 `56b51037…`），
标识为 `SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>`。
发布时不要改 logo、不要自造 `Simdex` / `SIMDEX` 等变体（见仓库 `references/16-naming-and-branding.md`）。

## 本地预览

```powershell
start index.html
```
