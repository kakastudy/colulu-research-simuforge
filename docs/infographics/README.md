# 工业求解器研发 · 方法论信息图

三张可独立发布的长图 + 一张指向案例的四号图。HTML 是可编辑源，`shots/*.png` 是发布件（2 倍像素密度）。

| # | 文件 | 主题 | 画布（CSS） | PNG |
|---|---|---|---|---|
| 1 | `01-workflow.html` | **研发工作流**：九阶段 / L1→L4 逼近 / 监察五指 / 三条合法终止 | 1440×2324 | `shots/01-workflow.png` · 2880×4648 · 1.2 MB |
| 2 | `02-simulation-system.html` | **仿真计算体系**：四层两链 / 帧结构 / S1–S6 门禁 / 13 分区 / 工具面 | 1440×2874 | `shots/02-simulation-system.png` · 2880×5748 · 1.5 MB |
| 3 | `03-skill-system.html` | **Skill 体系**：三层加载 / 17 篇路由 / 6 个脚本 / 34 条自检 / 双形态分发 | 1440×2318 | `shots/03-skill-system.png` · 2880×4636 · 1.2 MB |
| 4 | → [`../../Demo/boiler/infographic.html`](../../Demo/boiler/infographic.html) | **成果案例**：锅炉燃烧决策支持系统（含自迭代全流程自动截图） | 1440×6529 | `../../Demo/boiler/infographic.png` · 2880×13059 · 4.2 MB |

第四张属于案例，按"案例全部进 Demo"的约定放在 `Demo/boiler/`，本目录只留索引与指针。

## 预览与重出图

```powershell
start index.html                                   # 本地预览三张图
py -3 render.py 01-workflow.html 3400 2            # Chrome headless 截图 + 自动裁底 + 版面诊断
```

页高参考（窗口要给足，否则底部会被截断）：01 → 3400 · 02 → 4200 · 03 → 3800。
脚本会打印**左右边缘墨迹**（>15% 说明水平溢出）与**每 1/12 图高的墨迹分布**（判断大片空白或被截断）。

## 事实分级

- ①②③ 的结构、字段名、判据、阈值语义来自 [`../../skill/`](../../skill/) 的正文与 `selftest`（34 条断言），可逐条核对。
- ④ 的每个数字来自锅炉燃烧决策支持系统工程 `.simuforge/` 产物与验证报告，出处见 [`../../Demo/boiler/README.md`](../../Demo/boiler/README.md)。

## 品牌

三张图统一使用 `assets/simdex-logo.jpg`（181×141，6,186 B，sha256 `56b51037…`），
标识为 `SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>`。
发布时不要改 logo、不要自造 `Simdex` / `SIMDEX` 等变体（见 `skill/assets/industrial-solver-forge/references/16-naming-and-branding.md`）。
