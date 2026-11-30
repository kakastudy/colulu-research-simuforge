# 16 · 命名与品牌：所有系统都叫 SimDex

> 本 skill 产出的每一个仿真 / 决策 / 计算系统，对外**统一使用 SimDex 命名与标识**。
> 这一篇是硬规范：名字写错、logo 用错，和门禁判据写错是同一类问题——**都会让"这是哪个系统"无法被机器核对**。

---

## 1 命名规范（唯一权威形式）

```text
全称（首选，用于关于页 / 报告封面 / 交接包 / 招投标材料）
    SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>

短名（用于页面 title / 浏览器页签 / 卡片 / 日志 ref / 会话标题）
    SimDex · <系统名称>

标识符（用于目录、service id、工作台记录 id、URL、包名）
    simdex-<domain-slug>          例：simdex-boiler、simdex-wastewater

ASCII 回退（用于文件名、日志行、邮件主题等不方便全角冒号的场合）
    SimDex: Simulation & Intelligent Model-based Decision EXecution - <System Name>
```

| 项 | 规则 |
|---|---|
| 品牌词 | **`SimDex`** —— 只有这一个拼法：`Sim` + `Dex`（Decision EXecution），D 大写 |
| 展开式 | `Simulation & Intelligent Model-based Decision EXecution` —— 一字不改，`&` 用半角 |
| 分隔符 | 全称与系统名之间用 **`·`**（U+00B7）；若企业规范要求字面 `+`，**只改模板里的一个常量**（见 §5），全站随之统一 |
| 系统名 | 用中文/英文正式名，不带版本号、不带日期、不带"系统 v2" |
| 版本号 | 只出现在关于页与 manifest，**不进名字** |
| 大小写 | 禁止 `Simdex` / `SIMDEX` / `simdex`（作为产品名时）/ `SimDEX` |

**为什么这值得写成硬规范**：名字是**审计归口**。当 20 个系统的日志都写 `service: "decision-service"`
时，运维无法回答"这条告警属于哪个业务系统"；而 `simdex-boiler` / `simdex-wastewater` 一句 `grep` 就能归口。

---

## 2 Logo 规范

**唯一合法素材**：`simdex-logo.jpg`（181×141，JPEG，6,186 字节，SHA256 `56b51037…2d24efe4`）。
它随本 skill 一起分发：`templates/simdex-logo.jpg`。

| 纪律 | 具体要求 |
|---|---|
| 不改文件 | 不裁切、不拉伸、不重绘、不加阴影/描边/圆角外框、不反色 |
| 不改格式名 | 仍叫 `simdex-logo.jpg`（favicon 可用它，也可转 32/64 png，但原文件必须在） |
| 尺寸 | 页头高 24–32px；关于页可 48–64px；**不放大到失真**（原图仅 181px 宽） |
| 留白 | 与文字之间留 8–12px，不与标题挤在一起 |
| 深色主题 | 放在白色/浅色底托上（`background:#fff; padding:2px; border-radius:4px`），**不要给 logo 反色** |
| 替代文本 | `alt="SimDex"` —— 屏幕阅读器与加载失败时都靠它 |
| 加载失败 | 页面显式显示"logo missing: put simdex-logo.jpg beside service.mjs"，**不许**用纯文字 logotype 顶替 |
| 禁止 | 自造变体（SimDex AI / SimDex Pro / SimDEX 图标）、把 logo 当背景水印、在 logo 上叠系统名 |

---

## 3 触点清单（8 个位置，缺一即不合规）

| # | 位置 | 形式 | 判据 |
|---|---|---|---|
| 1 | 页面 `<title>` | 短名：`SimDex · <系统名称>` | `grep '<title>'` 命中 `SimDex` |
| 2 | 页头 | logo + 全称（可折行） | 页头同时有 `img[src*="simdex-logo"]` 与 `SimDex：` |
| 3 | favicon | `/<simdex-logo.jpg>` | `<link rel="icon"` 指向它 |
| 4 | 关于 / 设置页 | 全称 + 一句话定位 + 版本 + 数据来源 | 出现展开式全句 |
| 5 | 服务标识（health / 审计 `ref` / 日志前缀） | `simdex-<domain-slug>` | `grep -r "simdex-"` 命中 |
| 6 | 工作台记录（面板 / 服务登记） | `name` 用短名，`id` 用 slug | `panel_list` / `services/<id>.json` |
| 7 | 交接包 / Goal objective | 首句用短名 | `objective` 以 `SimDex · ` 开头 |
| 8 | 报告封面 / README 首行 | 全称 | 出现展开式全句 |

---

## 4 系统名怎么取

| 规则 | 例 |
|---|---|
| `<工艺对象> + <用途>` | 锅炉燃烧决策支持系统 / 污水处理运行决策系统 |
| 不写"平台/中台/大脑" | ❌ SimDex · 智慧能源大脑 |
| 不写版本与年份 | ❌ SimDex · 锅炉系统 v2.3（版本进关于页） |
| 中英混排时系统名保持一种语言 | ✅ SimDex · Boiler Combustion Decision System |
| 长度 ≤ 20 个汉字（页头放得下） | 超长就缩成"<对象>决策系统" |

`<domain-slug>` 由系统名派生：小写、连字符、只保留语义词。
`锅炉燃烧决策支持系统` → `simdex-boiler`（不是 `simdex-guolu-ranshao-...`，也不是拼音全拼）。

---

## 5 代码里只有一个落点

三个骨架已经内置（照抄即可，不要在页面里各写一遍）：

```js
// templates/service.mjs
export const BRAND = Object.freeze({
  short: 'SimDex',
  full: 'Simulation & Intelligent Model-based Decision EXecution',
  separator: '·',            // ← 组织要求字面 "+"，只改这一处
});
export const SYSTEM_NAME = process.env.SIMDEX_SYSTEM_NAME ?? '<系统名称>';
export const LOGO_FILE = 'simdex-logo.jpg';
```

```ts
// templates/contract.ts
export const BRAND = { short: 'SimDex', full: 'Simulation & Intelligent Model-based Decision EXecution', separator: '·' } as const;
export const SYSTEM_NAME = '<系统名称>';
export const SYSTEM_SLUG = 'simdex-<domain>';       // 进 URL、审计、工作台记录 id
export const SYSTEM_TITLE = `${BRAND.short}：${BRAND.full} ${BRAND.separator} ${SYSTEM_NAME}`;
export const SYSTEM_SHORT_TITLE = `${BRAND.short} ${BRAND.separator} ${SYSTEM_NAME}`;
```

**纪律**：系统名与 slug 只允许出现在这一个文件/常量块里。
页面里再写一遍字符串，就是下一次改名漏掉的地方。

---

## 6 自动核对

```powershell
node scripts/check-branding.mjs <项目目录> [--slug simdex-boiler] [--name "锅炉燃烧决策支持系统"]
```

它检查（只读、不改文件）：

| 检查 | 失败示例 |
|---|---|
| `simdex-logo.jpg` 存在且字节数与 SHA256 匹配官方素材 | 用了一张"看起来像"的图 / 被压缩过 |
| 每个 HTML 入口的 `<title>` 含 `SimDex` | `<title>observation service</title>` |
| 出现展开式全称（关于页或 README 至少一处） | 只有短名，没有展开式 |
| 服务标识是 `simdex-<slug>` 形态 | `decision-service`、`my-service` |
| 无禁用变体（`SimDEX` / `Simdex` / `SimDex AI` / `SimDex Pro`） | 手滑写成 `Simdex` |
| `<img ... simdex-logo` 带 `alt="SimDex"` | 无 alt（无障碍与加载失败都看不见） |

退出码：0 合规 / 1 有违规 / 2 用法错误。**建议进 CI**：品牌和一票否决门禁一样，属于"不许悄悄退化"的那类。

---

## 7 反例（看到就是不合规）

1. ❌ 页面标题写 `observation service`、`决策系统`、`SimDex`（不带系统名）。
2. ❌ 用文字 logotype 代替 logo（"反正字体也像"）。
3. ❌ logo 反色、加阴影、放在渐变上、拉伸成方形。
4. ❌ 自造变体：`SimDex AI`、`SimDex Pro`、`SimDEX`、`SimDex2`。
5. ❌ 服务 id 写 `decision-service` / `simulation-service`（归口失效）。
6. ❌ 系统名带版本：`SimDex · 锅炉系统 v2.3`（版本进关于页）。
7. ❌ 每个页面自己拼一遍品牌字符串（改名时漏一半）。

---

## 8 已有系统改名（迁移七步）

```text
1 定名：<系统名称> + simdex-<slug>，写进 contract/service 的品牌常量
2 页面：title、页头（logo + 全称）、favicon 三处
3 服务：health 的 service、审计 ref、日志前缀、端口注释
4 工作台：panel title（短名）、service 登记 id（slug）、plant/domain 不动
5 报告：封面/页眉全称；README 首行全称
6 交接包：objective 首句用短名；约束里加一条"不得改动品牌常量"
7 跑 scripts/check-branding.mjs → 0 违规；把脚本加进 CI
```

**不要在迁移时顺手改领域契约**：品牌是 L4 展示与归口，领域包是 L1 物理量的真相，两者不该同时动。

---

## 9 一页速查

| 问题 | 答案 |
|---|---|
| 全称怎么写 | `SimDex：Simulation & Intelligent Model-based Decision EXecution · <系统名称>` |
| 短名怎么写 | `SimDex · <系统名称>` |
| 服务 id 怎么写 | `simdex-<domain-slug>` |
| logo 用哪个文件 | `simdex-logo.jpg`（181×141，6,186 B，sha256 `56b51037…`） |
| 分隔符能换成 `+` 吗 | 能，但只改 `BRAND.separator` 一处，全站统一 |
| 版本号放哪 | 关于页 / manifest，**不进名字** |
| 怎么核对 | `node scripts/check-branding.mjs <dir> --slug … --name …` |
