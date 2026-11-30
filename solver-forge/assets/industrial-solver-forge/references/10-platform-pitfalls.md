# 10 · 平台边界：Windows 受管启动的六个坑与故障卡

> 这一篇是**故障手册**，不是设计文档。每个坑固定五行：
> **症状 / 根因 / 判据（可复跑）/ 修法 / 对应断言**。
> 判据必须能"再跑一次得到同样的红/绿"；写成"确认没问题""看起来正常"的，等于没写判据。

这六个坑与业务无关：任何"Windows 上受管启动 + 本机客户端协作"的项目都会踩。
它们的特点是一旦踩上就**看不出是坑**——系统"好像起来了"、"好像能跑"。

---

## 1 假成功：回了 `started:true`，端口从未 LISTENING

**症状**
点"启动"→ 接口回 `ok:true / started:true / pid:31224`，卡片不变绿，
`netstat -ano | findstr :8790` 从头到尾没有 LISTENING（案例实测）。日志文件是空的。

**根因**（三条同时成立才叫根因）
1. 把 **spawn 成功**当**启动成功**：进程创建返回了就回 `started:true`，没有就绪判定。
2. `stdio:'ignore'` 把子进程输出全扔掉：失败时手上没有任何证据。
3. **启动器交棒**：启动器（`wscript` / 包装批处理）拉起真正的服务后自己 **exit 0**，
   而此时端口还没通。程序如果把这个 `exit 0` 当"结束"或"失败"，或反过来当"成功"，两种都错。

> **关键细节：启动器 `exit 0` 之后仍要等端口。**
> `exit 0` 只说明"交棒成功"，不说明"服务可用"；`exit != 0` 才是"崩了"。
> 另外结果监听必须在 spawn 之后**立刻**挂上——交棒发生在几毫秒内，晚挂就把证据丢了。

**判据（可复跑）**

| 用例 | 构造 | 期望 `reason` | 不许出现 |
|---|---|---|---|
| 端口永不通 | 把 `startCommand` 指向一个 `exit 0` 的空脚本 | `exited`（带 `exitCode`）或 `starting` | `online` |
| 端口慢起 | 服务被延迟 300 ms 才开始监听 | `online`（等到了），`waitedMs ≥ 300` | `exited` |
| 端口被占 | 先起一个占位进程占住 8790 | `already-online` | `online`（分不清是不是自己的） |
| 脚本崩 | 脚本里 `exit /b 7` | `exited` + `exitCode:7` + `logPath` + `diagnostics` | 空错误信息 |

```js
// 判据的机器形态：三态必须有明确归属
assert(['already-online','online','starting','exited'].includes(r.reason));  // 没有第五态
if (r.reason === 'exited') assert(r.exitCode !== undefined && r.logPath && r.diagnostics);
```

**修法**——启动写成四步，每步都留证据：

```text
① 预检    projectPath 存在？startCommand 指向的脚本存在？批处理是否 LF-only？→ 创建进程之前就拒绝
② 有据启动 每次生成 <services>/.logs/<id>.launch.cmd（CRLF + cd /d + >> 追加日志），Windows 走隐藏启动器，回写真实 pid
③ 就绪判定 轮询记录里的 URL，直到 在线 / 进程退出 / 就绪窗口超时（案例 15 s）
④ 如实回报 reason ∈ already-online | online | starting | exited；早退抛错并带 exitCode+logPath+diagnostics
```

**对应断言**
- 端口不可达时 `reason !== 'online'`（**一条断言锁住整个坑**）。
- 启动器 `exit 0` + 端口慢起 → 最终仍是 `online`（防"把交棒当结束"）。
- 路由层：上游没起来 → **502**（区别于 400 请求不合法、409 冲突）。
- 验收脚本：`selftest/service-startup.mjs`（案例 8/8，含交棒用例）、
  `verify_service_e2e.mjs`（案例 `reason:"online"`、`waitedMs:867/1361`、`statusCode:200`）。

---

## 2 可见控制台窗口：CMD 黑窗 / Windows Terminal 接管

**症状**
每启一次服务就在桌面弹一个命令行窗口，标题就是 `node server\decision-service.mjs`。
设了 `windowsHide` 也没用；换成 `detached` 反而更糟。
案例实测：弹出来的是 **Windows Terminal**，窗口类 `CASCADIA_HOSTING_WINDOW_CLASS`，`rect=1199x616`，
创建时间与启动动作**同秒**。

**根因**
1. Windows 11 的"默认终端"会**接管**子进程的控制台——你隐藏了控制台，终端宿主还是会现身。
2. `windowsHide` 走的是 `CREATE_NO_WINDOW`，对"被接管"无效。
3. `detached` 走 `DETACHED_PROCESS`，而 `cmd.exe` 在这种形态下只能 `AllocConsole()` 自建控制台 → 保证弹窗。
4. 顺带一条：业务代码里自己 spawn 的 `python` 子进程漏了 `windowsHide`（案例有 3 处），一样弹。

**判据（可复跑）**
枚举顶层窗口，按窗口类统计**可见**窗口数：

```powershell
# verify_console_visible.ps1 -Port 8790
$hit = [ConsoleWindow]::List() | Where-Object {
  $_.Visible -and ($_.Class -eq 'ConsoleWindowClass' -or $_.Class -eq 'CASCADIA_HOSTING_WINDOW_CLASS')
}
if ($hit.Count -ne 0) { $hit | Format-Table Class,Pid,Title,Rect; exit 1 }   # 修前 pid=13512 class=CASCADIA… rect=1199x616
(Get-Process WindowsTerminal -ErrorAction SilentlyContinue | Measure-Object).Count   # 期望 0
```

期望：可见控制台窗口数 = **0**，`WindowsTerminal` 进程数 = **0**，服务自身控制台 `visible=False`。

**修法**——外层立刻子进程换成 **GUI 子系统**（`wscript.exe`），由它在内部用 WMI 以 `ShowWindow=0` 创建真正的服务：

```vbs
' service-launch.vbs
' 用法：wscript.exe //B //Nologo service-launch.vbs "<工作目录>" "<启动包装.cmd>" "<pid文件>"
Option Explicit
Dim fso, args, workDir, target, pidFile, pid, rc, startup, svc, shortPath, cmdLine
Set fso = CreateObject("Scripting.FileSystemObject")
Set args = WScript.Arguments
workDir = args(0) : target = args(1) : pidFile = args(2) : pid = 0
On Error Resume Next
shortPath = fso.GetFile(target).ShortPath          ' 8.3 短路径：消除空格，避免嵌套引号（见 §5）
If Err.Number <> 0 Or shortPath = "" Then shortPath = target
cmdLine = "cmd /d /s /c " & shortPath              ' 命令行只留一层
Set startup = GetObject("winmgmts:root\cimv2:Win32_ProcessStartup").SpawnInstance_
startup.ShowWindow = 0                             ' 关键：不显示窗口
Set svc = GetObject("winmgmts:root\cimv2:Win32_Process")
Err.Clear
rc = svc.Create(cmdLine, workDir, startup, pid)    ' 第 4 参是 [out]，必须赋值式
fso.CreateTextFile(pidFile, True).WriteLine "rc=" & rc & " pid=" & pid & " err=" & Err.Number & " cmd=" & cmdLine
On Error GoTo 0
```

```bat
@echo off
rem <services>/.logs/<id>.launch.cmd —— 每次启动重写，必须 CRLF（见 §3）
chcp 65001 >nul
cd /d "<projectPath>"
<startCommand> >> "<logPath>" 2>&1
```

人工入口用 `启动仿真系统.vbs`（`WScript.Shell.Run(cmd, 0, False)`），别用 `.cmd` 双击自测。

**对应断言**
- 启动形态是 **GUI 子系统**（`wscript`）+ `ShowWindow=0`，不是 node/cmd 直起。
- 所有内部 spawn（含 python 子进程）都带 `windowsHide:true`。
- 可见控制台窗口数 = 0（含 `CASCADIA_HOSTING_WINDOW_CLASS`）。

---

## 3 LF-only 批处理：被拉起就 `exit=255`

**症状**
同一份 `start-service.cmd`，**双击能跑**，被程序拉起 → `exit code 255`，
报"`…' 不是内部或外部命令`"加"系统找不到指定的文件"。
案例子节：首字节 `40 65 63 68 6F 20 6F 66 66 0A`（`@echo off` + `0x0A`），`CRLF=0 / LF=15`。

**根因**
文件被存成 **LF-only**。`cmd.exe` 按 ANSI 代码页切行，遇到 LF-only 会把整段行尾吞掉，
于是**中文注释被切碎当成命令**执行——报错指向的行号与真实问题毫无关系。

**判据（可复跑）——A/B 对照，同一内容只换行尾**

| 组 | 文件内容 | 行尾 | 观测 |
|---|---|---|---|
| A | 完全一致 | LF-only | `exit={"code":255}`，`port8790=false` |
| B | 完全一致 | CRLF | `exit=null`（进程仍活），`port8790=true` |

预检必须**读字节**判定并在 **spawn 之前**拒绝：

```js
function assertCrlf(filePath) {
  const b = readFileSync(filePath);
  let crlf = 0, bareLF = 0;
  for (let i = 0; i < b.length; i++) {
    if (b[i] === 0x0a) { if (i > 0 && b[i - 1] === 0x0d) crlf++; else bareLF++; }
  }
  if (bareLF > 0 && (crlf === 0 || bareLF > crlf)) {
    throw new PreflightError(`${filePath} 是 LF-only 批处理（CRLF=${crlf} bareLF=${bareLF}），`
      + `cmd.exe 会把它切碎；请以 CRLF 保存（生成器里写 \\r\\n）`);
  }
}
```

**修法**
1. 一律 CRLF 保存（`.cmd` / `.bat` / `.vbs` 全转）。
2. **程序生成的批处理必须 CRLF**——生成器里写 `\r\n`，不是 `\n`。
3. 仓库根加 `.gitattributes`：`*.cmd text eol=crlf`、`*.bat text eol=crlf`，
   或加一条 CI 检查（否则这个坑会以"莫名其妙的 255"再来一次）。

**对应断言**
- 预检拒绝时 **`spawn` 调用次数 = 0**（关键：拒绝发生在创建进程之前，不是之后）。
- 断言的是**调用形态**（注入 spy 的 `spawnFn`），不是结果巧合。
- 生成器单测：生成文件的字节里 `bareLF === 0`。

---

## 4 端口/地址写死：客户端端口每次现选

**症状**
迭代页报"本机客户端桥不可用（`http://127.0.0.1:37027`）：`fetch failed`"，
而桥其实活着——`GET :24486/iterate-bridge/api/ping → ok:true`。
案例里同一个客户端实测出现过 `24987 / 24486 / 9807`（每次启动现选）。

**根因**
1. 客户端 Web 端口**每次启动现选**，任何写死的值迟早作废。
2. 宿主只把地址注入到"**工具子进程**"的环境里，**被它拉起的受管服务继承不到**。
3. `~/.dsh` / `%APPDATA%` 里没有落盘端口，所以"去读配置文件"这条路也不通。

**判据（可复跑）**

| 用例 | 构造 | 期望 |
|---|---|---|
| 清空注入 | `unset DSH_WEB_URL` 后重启服务 | `/api/bridge/probe` 仍 `ok:true`，`base` = 当前真实端口 |
| 指纹按名认 | 起一个假服务占住另一个回环端口 | 必须**不**被认成桥（认错 = 打到别人的接口上） |
| 桩桥不误判 | 回环上开一个随便什么 HTTP 服务 | 探测结果为空并给"回环 N 个监听端口里没找到 iterate-bridge" |

**修法：双端兜底**

```text
宿主侧（下发）  把 req.headers.host（就是当下的宿主地址）注入成 env.DSH_WEB_URL 交给被启动系统
                没给 origin 就继承，绝不塞一个假地址
消费侧（自发现）env DSH_WEB_URL → env DSH_CLIENT_PORT → netstat 枚举回环 LISTENING → 并行 ping 指纹
                命中即缓存 30 s；失败强制重解析
```

```js
// 消费侧探测（伪代码，可直接改）
async function resolveClientBase({ force = false } = {}) {
  if (!force && cache.base && Date.now() - cache.at < 30_000) return cache.base;
  const env = process.env.DSH_WEB_URL?.replace(/\/+$/, '') ?? null;

  const ports = await listeningLoopbackPorts();                 // netstat -ano -p tcp，只取 LISTENING 且 127.0.0.1/0.0.0.0
  const candidates = [env, ...ports.map((p) => `http://127.0.0.1:${p}`)].filter(Boolean);

  const probed = await Promise.all(candidates.map(async (b) => ({
    b, j: await ping(b, b === env ? 4000 : 600),                // 环境变量地址多等 4 s，扫端口每个 600 ms
  })));
  const hit = probed.find((x) => x.j && String(x.j.bridge ?? '').includes('iterate-bridge'));  // 按名认，不按端口认
  cache = hit ? { base: hit.b, at: Date.now() } : { base: null, at: 0 };
  if (!hit) log.warn(`回环 ${ports.length} 个监听端口里没找到 iterate-bridge`);
  return hit?.b ?? null;
}
```

**对应断言**
- 清空 `DSH_WEB_URL` 后仍能解析到 base（一条断言锁住"不写死"）。
- 宿主给了 origin → 子进程 `env.DSH_WEB_URL` 就是它；没给 → `undefined` 继承（不塞假值）。
- 指纹断言：假服务不被认成桥。

---

## 5 命令行嵌套引号：WMI `Create` 返回空值

**症状**
服务**一声不响地不启动**：没有弹窗、没有日志、连退出码都没有。接口给的错误信息是空的。

**根因**
`cmd /c ""C:\Program Files\...\x.cmd""` 这类**双层引号**在某些创建接口（典型是 WMI `Win32_Process.Create`）
下直接失败并返回**空值**；调用方拿到空 `rc` 又没断言，于是"什么都没发生"。

**判据（可复跑）**
创建结果必须回**非空** `rc`，且 pid 文件的 `cmd=` 字段里能看到**真正被执行的**命令行：

```text
rc=0  pid=<非零>  err=0  cmd=cmd /d /s /c C:\PROGRA~1\APP\SVC\LAUN~1.CMD
```

`rc` 为空、`pid=0`、`err != 0`、或 `cmd=` 里出现双层引号 → **立即失败**，不要继续等端口。

**修法**
1. 用 `FileSystemObject.GetFile(target).ShortPath` 取 **8.3 短路径**，把路径缩成无空格形态；
   取不到再退回原路径（但要接受"可能有引号"的风险，并在日志里标出来）。
2. 把"进哪个目录、输出到哪、编码设什么"全部放进**包装批处理**，命令行只留一层 `cmd /d /s /c <shortpath>`。
3. `cmd=` 落盘。没有这一行，下次同一个坑你会再查一天。

**对应断言**
- `rc` 非空且 `pid > 0` 才算"创建成功"（创建成功 ≠ 服务启动成功，见 §1）。
- pid 文件里 `cmd=` 含短路径、**不含** `""`。

---

## 6 产物陈旧：dist 没重建 / 标题乱码 / CFD 场是旧的

**症状（三副面孔，一个病）**
- A：源码改了页面没变；`dist/index.html` 标题是乱码（案例 `SimDex 路 閿呯倝…`），源码 `index.html` 正常。
- B：CFD 面板显示旧场，负荷阶跃之后看不到任何变化。
- C：更早一版是**帧输入没叠加场景扰动**，导致 CFD / 给煤机胶囊完全看不到负荷阶跃。

**根因**
1. 静态产物**没有新鲜度判定**，`dist` 是不是比源码旧，没人知道。
2. 文本在构建时被错误编码（读文件没按 UTF-8），或**运行时拼接**导致同一段文字两处不同。
3. 异步重算（案例每 8 帧一次）期间**没人标记"这份场是旧的"**——旧数据以"当前值"的身份显示。

**判据（可复跑）**

| 对象 | 判据 |
|---|---|
| 构建产物 | `dist` 缺失 **或** mtime 旧于源码 → 自动重建；构建后标题与源码**逐字相同**（`diff` 为空） |
| 编码 | 产物里 `grep` 目标中文串命中，且不出现 `�` / 乱码码位 |
| 异步产物 | 重算**之前** `state.cfd.meta.stale === true`；重算完成写 `false` + `updatedAt` |
| 工况传递 | CFD 工况必须由**叠加了 `input_scale`/`offset` 的帧输入**推导（案例负荷阶跃后 `Q_comb 834→943 MW`） |

**修法**
1. 启动脚本里 `dist` 缺失/过期即 `npm run build`；**不手工拷贝**构建产物。
2. 文本一次性固化进产物，不在运行时拼；构建脚本显式 `encoding:'utf8'`。
3. 异步产物一律带 `stale` 标记：重算前 `true`，完成后 `false`；UI 上 stale 时**必须**视觉可辨。
4. 帧输入叠加扰动要在**一个地方**做（帧构造函数），别在消费点各叠一次。

**对应断言**
- 删掉 `dist` → 启动后产物存在且标题逐字正确。
- 负荷阶跃场景下 CFD 的 `Q_comb` 必须变化（案例 `834→943 MW`）；不变 = 工况没传进去。
- 重算前 `stale === true`（一条断言锁住"旧场不冒充新场"）。

---

## 7 六坑之外：三个"协作坑"

### 7.1 桥投递四条断言（`accepted:true` 但侧边栏看不见、也不是 goal 模式）

**症状**：桥回 `accepted:true`，客户端侧边栏没有新会话，且不是 goal 模式。
**根因**：① 只传 `cwd` 不传 `workspaceId`——只有走 `workspaceId` 分支才会 `attachSession`，会话没挂进工作区 → UI 不可见；
② 只调 `prompt()` 没调 `goals.create(agent,{objective})`——只投普通消息**没有 goal-round driver**。

```js
assert(res.sessionId)            // ① 会话建了
assert(res.goalId)               // ② goal 建了（null = 普通会话）
assert(res.goalMode === true)    // ③ 桥自己承认是 goal 模式
assert(res.attached !== false)   // ④ false = 没挂进工作区；null = 无法确认，必须告警
```

任一不满足 → 迭代状态记 `delivered-degraded` 并明说原因，**绝不当"已投递成功"**。
另两条前置：`prompt(request, signal)` 第二参**必须是 AbortSignal**（误传对象 → `signal.throwIfAborted is not a function`）；
`agents.get(sessionId)` 在 `create` 之后可能还没注册（竞态）→ 200 ms 后重试 1–2 次。

### 7.2 ESM 插件热更新不生效（必须重启客户端）

**症状**：改了插件源码，行为一点没变；日志里还是旧版本号。
**根因**：插件按 ESM 在**宿主启动时**装载，运行中的内存仍是旧模块；"保存文件"不会重新 import。
**判据**：改一行可观测的输出 → 不重启客户端 → 输出**不变**（证明必须重启）；重启后 → 输出变化（证明改动本身生效）。
**修法**：把"重启客户端"写成操作步骤，并在 `ping` 回体里带上插件版本号，让"是不是旧版"**可判**而不是靠猜。
**断言**：`ping.version` 与仓库 `package.json`/源码版本常量一致（不一致 → 报"运行的是旧版，请重启"）。

### 7.3 SSE 封套未解包

**症状**：帧恒为空，所有面板全空，但连接状态显示"已连接"。
**根因**：服务发的是 `{type:'frame', frame}` 封套，前端把整个封套当 `frame` 用。
**判据**：前端消费后 `frame.metrics` 非空且 `frame.index` 单调递增；解包失败时 `index` 会缺失或不动。
**修法**：取 `parsed.frame`；服务端 `broadcast()` 统一 `data: ${JSON.stringify(obj)}\n\n`；
前端按 `type` 分派（`frame` / `iteration` / `goal` / `cfd`），未知 `type` 记 warn 而不是静默丢弃。

---

## 8 故障卡模板（复制这张表，填你自己的）

每类真实事故**一张卡**，卡号连着一个可复跑脚本。填不满"判据"和"验收脚本"两列的，不算卡。

| 字段 | 内容 |
|---|---|
| 卡号 / 日期 | |
| 症状 | （用户看到什么，逐字抄报错原文） |
| 根因 | （能复现的最小机制，不是"可能是环境问题"） |
| 判据 | （可复跑：什么构造 → 什么观测 → 红还是绿） |
| 修法 | （改了什么，为什么不是别的改法） |
| 对应断言 | （加进自检的那一条，写清断言表达式） |
| 验收脚本 | （文件名 + 上次跑的结果，例：8/8） |
| 被否决的方案 | （试过但没采用，附否决理由——防止下一个人重走） |

| 症状 | 根因 | 判据 | 修法 | 验收脚本 |
|---|---|---|---|---|
|  |  |  |  |  |
|  |  |  |  |  |
|  |  |  |  |  |

> 卡是**资产的形态**，不是文档的形态：一张卡 = 一条不会重犯的错。
> 事故清单与脚本清单必须**一一对应**，缺脚本的卡会在三个月后原样复发。

---

## 9 测试纪律

**9.1 注入式自检：把不可控依赖做成参数**

不要 mock 掉被验证的东西——把 `spawn` / `sleep` / 时钟变成构造参数，注入 spy：

```js
const store = new ServiceStore({ projectRoot, spawnFn: spy, sleepFn: fastTimer, pidWaitMs: 40 });
await store.start(id, { origin: 'http://127.0.0.1:24486' });
assertEq(spy.calls[0].options.windowsHide, true);                          // 形态
assertEq(spy.calls[0].options.env?.DSH_WEB_URL, 'http://127.0.0.1:24486'); // 真的传了
```

判据：一条断言要能区分"**真的传了**"和"**恰好没炸**"。

**9.2 一次事故一条断言**

| 事故 | 断言 |
|---|---|
| 假成功 | `reason === 'starting'`（活着没通）/ `exited`（早退），永不为 `online` |
| 黑窗 | 启动形态是 GUI 启动器 + `ShowWindow=0`；可见控制台窗口数 0 |
| LF 批处理 255 | 预检拒绝 + `spawn.calls.length === 0` |
| 端口写死 | 清空 `DSH_WEB_URL` 仍能解析到 base |
| 交棒被误杀 | 启动器 `exit 0` + 端口慢起 → 仍 `online` |
| 嵌套引号 | pid 文件 `rc` 非空、`cmd=` 无 `""` |
| 产物陈旧 | 删 `dist` 后启动，标题逐字正确 |
| SSE 封套 | `frame.metrics` 非空且 `frame.index` 递增 |

**9.3 变异门：故意埋错，测试必须变红**

把 `windowsHide` 删掉、把就绪判定改回"spawn 即成功"、把字段白名单放宽一格、把 CRLF 生成器改回 `\n`——
**自检必须变红**。全绿说明测试没有咬合力，只是在跑。

**9.4 一票否决**

硬门禁（守恒残差、有限性、物理域）任一条 FAIL → 整体 FAIL，不做加权平均，不许调阈值绕过。
"稳健性"结论要求 **≥2 个互异工况**；单工况 pass 只能算 `TESTED`（成熟度定义见 `references/06-gates-and-evidence.md`）。

---

## 10 一页速查

| 现象 | 先看哪里 |
|---|---|
| 回了 `started:true` 但打不开 | `reason` 四态 + `netstat -ano \| findstr :<port>` + `.logs/<id>.log` 末尾 12 行 |
| 启动器 exit 0 却"没起来" | 交棒后是否继续等端口（`exit 0` ≠ 可用） |
| 弹黑窗 / 弹 Windows Terminal | 窗口类是不是 `CASCADIA_HOSTING_WINDOW_CLASS`；启动形态是不是 `wscript` |
| `.cmd` 莫名 `exit=255` | 文件字节：`CRLF=0 / bareLF>0`？先转 CRLF 再谈别的 |
| 连不上客户端 / `fetch failed` | `.pid` 里 `cmd=` 的地址 vs 当前客户端真实端口；清空 `DSH_WEB_URL` 复测 |
| 服务一声不响不启动 | pid 文件的 `rc=` 是否为空（嵌套引号坑） |
| 页面改了没变 / 标题乱码 | `dist` 是否存在且比源码新；构建编码 |
| 场/图是旧的 | `meta.stale` 是否被置 `true`；帧输入有没有叠加扰动 |
| 投递成功但侧边栏没会话 | 四条断言：`sessionId/goalId/goalMode/attached` |
| 改插件没用 | 插件是 ESM，**必须重启客户端**；查 `ping.version` |
| 面板全空但"已连接" | SSE 封套：取 `parsed.frame` 而不是 `parsed` |

> **最后的纪律**：任何"修好了"都必须能指到一个**可复跑的验收脚本**；
> 指不到，就当没修——因为下一个人无法区分"修好了"和"这次恰好没触发"。
