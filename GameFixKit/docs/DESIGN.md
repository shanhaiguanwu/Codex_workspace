---
name: GameFixKit
description: 浅色 Windows 个人工作台的共享视觉系统
colors:
  background: "#f2f5fa"
  surface: "#ffffff"
  rail: "#eaf0f8"
  ink: "#172b4d"
  muted: "#53647c"
  border: "#d6deea"
  accent: "#2459b8"
  selected: "#d9e7fc"
  success: "#176b43"
  warning: "#995100"
  danger: "#ad2834"
  button-hover: "#eaf0fa"
  accent-hover: "#19458f"
  disabled-background: "#dae1ed"
  disabled-text: "#67758a"
  navigation-hover: "#dfe8f6"
  heading-background: "#eef3fa"
  scrollbar: "#bdcadd"
typography:
  headline:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "18pt"
    fontWeight: 700
  brand:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "17pt"
    fontWeight: 700
  title:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "12pt"
    fontWeight: 700
  body:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "10pt"
    fontWeight: 400
  label-strong:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "10pt"
    fontWeight: 700
  table-heading:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "9pt"
    fontWeight: 700
spacing:
  compact: "6px"
  field: "8px"
  pane: "10px"
  control: "12px"
  navigation: "14px"
  section: "18px"
  shell-block: "20px"
  shell-inline: "24px"
components:
  button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    padding: "8px 12px"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.surface}"
    typography: "{typography.body}"
    padding: "8px 12px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
    textColor: "{colors.surface}"
  button-danger:
    textColor: "{colors.danger}"
    typography: "{typography.body}"
    padding: "8px 12px"
  navigation:
    backgroundColor: "{colors.rail}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    padding: "10px 14px"
  navigation-selected:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.accent}"
    typography: "{typography.label-strong}"
    padding: "10px 14px"
  entry:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    padding: "7px"
  table-heading:
    backgroundColor: "{colors.heading-background}"
    textColor: "{colors.muted}"
    typography: "{typography.table-heading}"
    padding: "9px 10px"
  table-row:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    height: "34px"
---

# DESIGN — GameFixKit 设计说明

## Overview

**Creative North Star: "浅色 Windows 个人工作台"**

视觉规则从现有 Tkinter 实现提取，服务于中文桌面操作。
环境体检与闲鱼选品使用同一主窗口和导航方式，业务能力和安全约束由 PRODUCT.md 与后文架构说明维护。

**Key Characteristics**

- 浅蓝导航、白色工作面与深色文字形成明确分区。
- 蓝色用于主操作、当前位置和焦点，状态使用语义色。
- 标准桌面控件承担输入、选择、表格和确认操作。
- 页面状态、编辑内容和异步请求有明确的保留与关闭行为。

记录依据为 gamefixkit/theme.py、ui.py、market.py 和 shopping.py。
用户已选择稍后自行检查界面，本轮文档不代表视觉验收通过。
下列尺寸来自 Tkinter 源码，正数字号为点，布局距离为像素。

## Colors

调色板以冷白和浅蓝为工作背景，深蓝文字维持阅读层级。
sidecar 中的合成色阶与 HTML/CSS 片段用于设计面板预览，原生实现以 theme.py 为准。

### Primary

accent 用于主要保存操作、导航当前位置和焦点。
selected 用于选中的导航项、表格行和文本选择。
accent-hover 用于主按钮悬停，navigation-hover 用于普通导航悬停。

### Neutral

surface 用于工作区域和输入区域，rail 用于导航背景。
ink 用于主要内容，muted 用于说明、状态和表头。
border 用于控件轮廓，heading-background 用于表格表头。
disabled-background 与 disabled-text 用于不可操作的控件。
background 与 scrollbar 承担滚动区域和滚动条的色调。

### Status

success、warning、danger 分别表示正常、警告和错误。
Danger.TButton 使用 danger 标记删除操作。

## Typography

界面复用 Microsoft YaHei UI 的中文桌面字形。
页面标题、品牌、分组标题、正文和表头的角色在 frontmatter 中定义。
日志仍使用现有 Consolas 等宽字体，不能据此扩展出新的标题字体。

窗口标题来自当前页面，说明位于标题下方。
品牌和页面标题保持独立角色，普通按钮与导航使用正文层级。

## Layout

主窗口由固定左侧导航和可伸缩工作区组成。导航宽度为 192px，
主工作区使用横向 24px、上方 20px、下方 12px 的留白。
窗口最小为 1000×680，初始尺寸根据屏幕范围限制在上限 1280×820 内。

主窗口中的监控面板隐藏 Notebook 标签，由左侧导航选择已注册页面。
直接打开兼容的 MonitorWindow 时保留 Notebook。
现有页面对象在切换工作区时保留，表单、检测结果与结果页位置随之保留。

结果页使用可调整宽度的列表与详情分区，伸缩权重为 3 比 2。
任务页使用任务列表与分组表单，伸缩权重为 2 比 3。
表单使用滚动区域，字段聚焦时只在必要位置调整滚动。
关键词模式隐藏 AI 需求、图片分析和提示词字段。

## Elevation & Depth

界面使用平面色块、控件轮廓和原生分隔条建立层级。
源码没有实现自定义阴影或装饰性动效，文档不新增这些规则。
不定进度条仅在请求进行时显示，并在请求完成后停止。

## Shapes

按钮、输入框和表格继承 Tkinter clam 主题的桌面轮廓。
环境体检的上下分隔条使用原生 Tk PanedWindow，支持窗格最小高度与可见拖动手柄。
主题配置了细边框和文本框焦点轮廓，没有声明圆角令牌。
颜色令牌和控件样式由 theme.py 集中维护。

## Components

### Buttons

普通按钮使用白底、细边框和正文层级。
主要保存操作与商品原页入口使用 Primary.TButton。
删除操作使用 Danger.TButton，文字与确认流程共同表达风险。
请求期间管理按钮禁用，处理结束后恢复。

### Inputs / Fields

单行输入和下拉框分别复用 TEntry 与 TCombobox。
多行编辑框使用边框和聚焦颜色。密钥使用遮罩，并提供单独的清除选择。
Form 的修改判断用于关闭、刷新和切换编辑对象时的提示。
异步管理请求期间，表单与相关输入暂时禁用。
地区字段可打开省市区级联选择器，定时字段提供常用 Cron 菜单；两者只编辑表单，仍需保存。

### Navigation

Nav.TButton 与 Selected.Nav.TButton 提供普通、悬停、选中和焦点状态。
当前页由 PAGE_TITLES 和 PAGE_HINTS 提供标题与说明。
监控页面通过 pages 注册；新增页面同时维护左侧导航、读取入口和状态处理。
运行总览独立展示概况、任务结果表和最近活动；优化建议跳到任务编辑，不自动保存或启动。
独立工作台的 Notebook 标签切换与主窗口导航使用同一页面加载入口。
总览下部以「重点结果价格」和「最近活动」标签切换，避免挤压主表。
最近活动使用可选择表格，支持按钮、双击和 Enter；无结果的任务活动只导航到任务页并保留编辑。

### Tables and details

表格复用统一行高与表头样式，选中行使用 selected 和 ink。
选品列表的详情区展示商品标题、筛选理由、价格参考与原页入口。
「商品详情」内使用「商品、卖家、分析、原始」四页，保留外层价格统计/曲线位置。
商品页按筛选概况、商品信息、价格参考、采集状态分组；卖家页整理资料、发布商品和评价；
分析页先展示原分析结论，再展示逐项结论/说明/依据，未知字段保留名称与原值。
使用统一字体、分组标题与可选择的只读文本，不将数据中的 HTML/URL 转成主动控件。
展开详情复用同一组件，默认 720×600、最小 480×360；选择变化与主详情同步，无选择时清空旧记录。
同一商品自动刷新保留子页与滚动位置，内容未变化时不替换文本。标题区截短长标题，正文保留完整值。
格式化阅读页每页最多 60000 字符、最多 8 层嵌套，达到边界明确提示查看原始记录；原始页按需显示完整紧凑 JSON。
价格统计使用中文字段；均价/中位价曲线分别复用 accent 与 warning 颜色，并带文字图例。
曲线点选、左右方向键与 Home/End 可切换日期，显示日期及两类价格；缺失数据不连线或补零。
曲线区域过小时提示展开；展开窗口为 680×440、最小 480×320，保留主窗口内容并支持调整大小。
没有选中商品或没有结果时显示下一步提示。
结果集下拉显示任务名称，内部保留真实文件名；元数据不可用时显示文件名。
商品图片使用应用内非模态窗口，逐张确认加载来源，内存缩略图随窗口缩放；失败可重试或查看原页。
JPEG/PNG/GIF/BMP/WebP 共用来源、大小与尺寸边界；WebP 使用 Windows 原生解码器，缺失时提示原页。
列表以独立 Treeview 样式保留 60 像素行高与 48 像素缩略图，缺图/待加载/失败均有文字状态。
「加载本页缩略图」按本页最多 20 个去重主图地址确认，后台逐张读取，主线程显示；同一按钮可取消剩余请求。
逐张失败可重试，不显示原始异常；仅缓存当前页，刷新按相同地址复用，不自动获取新图片。
选品页仅列表与详情所在行伸缩，分页、商品动作、文件动作及底部状态保留所需高度；
任务、账号、日志和提示词同样保留工具栏与页脚空间。结果表提供横向和纵向滚动。
任务表提供双向滚动，显示启用状态、下次执行时间与倒计时；刷新状态保留编辑，重新读取仍须确认丢弃。
闲鱼工作区顶部提供「查找任务」，非模态窗口按名称、关键词、需求、地区本机筛选，显示前 6 条匹配与总数。
搜索窗口默认 640×440、最小 480×360，方向键选择、Enter/双击打开、Escape 关闭。打开前只读复核任务仍存在；
同一任务保留草稿，切换其他任务需确认丢弃编辑，关闭查找不导航或保存。搜索词仅存在内存。
选品排序栏提供「本地商品分析」，与图片预览相邻；选中商品后打开独立非模态窗口，默认 760×680、最小 560×640。
窗口冻结所选商品快照，配置区提供地址、模型、等待上限及选品要求，原有模型页配置不混用。
地址行提供「读取模型」，模型行提供「测试连接」，模型输入改为可编辑下拉框，候选只来自显式读取。
读取不覆盖手填名称，空列表/读取失败给出检查服务或手工填写的下一步。地址变化清除旧候选，模型变化使测试通过提示失效。
测试发送固定文字，不动本地/原分析页内容；页脚报告简单结构化测试结果与往返用时，明确不代表选品效果。
两项操作分别确认，沿用单在途请求、输入冻结、停止等待和关闭取消；关闭后不更新已销毁控件，过期地址回包丢弃。
「本地分析」「原分析（保留）」「发送文字预览」为只读页签，另有「商品图片」页选择、加载、预览与移除一张商品图。
图片预览随窗口缩放，提示最长边 512、细小文字/真伪/维修限制；没有允许来源图片时给出继续文字分析的提示。
底部「文字分析」「图文分析」分开，后者在图片成功加载后启用；每次发送分别确认，加载本身不推理，文字模式不带已加载图片。
结果头显示本次模式及图文所用图片序号/来源主机/尺寸，保留原分析与冻结商品对象；文字连接测试不作为看图能力证明。
保存配置与发送分析分别确认；请求期间冻结本窗口输入、提供停止等待，所有 Tk 更新仍经结果面板队列回到主线程。
成功区分推荐/不推荐/待确认；失败、超时、截断输出和用户停止均显示未完成，不拿失败充当商品结论。
结果不会随列表自动刷新或后续选择而改换对象，允许打开多个快照窗口，但同一结果面板串行处理请求。
结果自动刷新保留筛选、排序、页码、仍存在的商品选择和当前详情标签；读取失败保留旧数据。
屏蔽词使用多行编辑框，可取消或清空；编辑期间暂停结果自动刷新。
AI 生成进度使用可关闭、重开的非模态窗口，固定中文步骤和状态区分等待/进行/完成/失败，不显示原始敏感错误。
总览复用 PriceTrend 显示重点结果的均价/中位价，明确标注来源；小窗可展开，空值和错误沿用结果页规则。
重点结果变化时清空主图和展开图，同一结果价格读取失败时标注数据可能过期，不清除有效总览统计。
结果页启动恢复上次文件与筛选/排序，页码回到 1；不存在的文件回退到可用结果。
底部记忆状态独立于网络请求状态，持续显示保存/读取失败，不让「请求完成」掩盖存储问题。

### Loading and feedback

管理页面显示本机连接状态和操作状态。
请求结果通过后台队列和 after 回到主线程，失败后恢复控件。
任务/结果/总览轮询共用 15 秒回调，只读取活动页面；本机倒计时单独每秒更新，退出时取消所有回调。
日志和提示词使用可滚动文本区域。
日志自动刷新和自动滚动使用独立开关，关闭自动滚动后增量读取与手动刷新保留阅读位置，历史前插保留原正文锚点。
日志任务列表刷新按 ID 保留选择，无选择时优先运行中任务；空列表清空旧任务文本，避免错认归属。
通知设置常驻显示最近一次逐渠道测试结果，失败给出检查配置/服务日志的下一步；新请求开始和失败均替换旧结果。
只使用固定渠道名称与严格布尔结果，不呈现服务端标签、消息、响应正文或密钥。切换页面保留报告，不自动重试外部请求。
环境体检日志使用 Consolas 10 点字和内边距，默认请求 8 行，窗格至少保留 160 像素。
检测列表默认请求 8 行，避免挤压日志；上下区域可通过 8 像素宽分隔条调整。
支持的 1000×680 与 1280×820 尺寸下，日志正文需能同时显示至少 6 行。
关闭时按当前编辑和请求状态提示，已有安全确认继续由业务入口处理。

## Do's and Don'ts

### Do

- Do 复用 theme.py 的颜色与控件样式。
- Do 通过统一导航注册页面，提供对应标题、说明、读取动作和状态处理。
- Do 在新表单中保留键盘遍历、滚动、修改检测和请求期间的禁用行为。
- Do 让新的空状态和失败提示说明可以采取的下一步。

### Don't

- Don't 把模拟结果呈现为真实商品分析。
- Don't 在工作区切换时重新创建页面并丢弃未保存编辑。
- Don't 用视觉状态代替真实连接、请求或系统修复结果。
- Don't 把尚未完成的截图检查写成通过记录。

## 1. 目标与非目标

**目标（个人使用）**：游戏打不开/报错时，快速回答三个问题：
1. 缺了什么（VC++ 运行库、DirectX 旧组件、.NET、核心服务、网络）；
2. 能不能修、怎么修、风险多大；
3. 修坏了能不能退回去。

**非目标（与"原分析软件"的关键差异）**：
- ❌ 不做"一键全自动"：每个修复项都要用户显式选中/确认；
- ❌ 不静默下载执行未知 EXE；只调用微软官方固定 URL 的安装包（或用户自备离线包）；
- ❌ 不删除注册表键/服务、不改 ACL、不禁用系统计划任务、不碰杀毒软件；
- ❌ 不在修复后隐藏行为：所有动作写日志 + 备份库，可审计、可回滚。

## 2. 架构

```
CLI (cli.py) / GUI (ui.py)
        │
        ├── detect.py    只读体检：运行库 / DirectX / .NET / 服务 / 网络 / 游戏库 / 系统
        │        └── core.py（注册表读取、sc 查询、hosts 读取、DOS 信息）
        │
        ├── boost.py     GameBoost 套餐：4 个注册表目标 + 电源方案的白名单与只读状态
        │
        ├── repair.py    修复计划 + 执行 + 回滚
        │        ├── Executor：校验管理员 → 确认 → 解析安装包 → 校验 → 执行 → 记备份
        │        └── rollback()：按备份库恢复注册表 / 服务启动类型 / 文件
        │
        └── core.py      路径/日志/提权/注册表/服务/BackupStore/下载/验签
                 └── catalog.py  官方 URL、DLL 清单、服务白名单、平台配置
```

- **纯标准库**：`tkinter` / `sqlite3` / `ctypes` / `urllib` / `winreg` / `subprocess`，零第三方依赖（与库内 FetchDock 等项目风格一致）。
- **运行时目录**：默认 `%LOCALAPPDATA%\GameFixKit\`（`logs/`、`cache/`、`backups/`、`backup.db`）；可用环境变量 `GAMEFIX_HOME` 覆盖（测试/便携模式）。

## 3. 检测规则（只读）

| 类别 | 数据源 | 判定 |
|---|---|---|
| VC++ 运行库 | 4 个卸载项视图（HKLM/HKCU × 64/32）DisplayName | 按年份（2005/2008/2010/2012/2013/2015-2022 或 2022/v14）与架构（x64/x86）归类；2015-2022 缺失 → 可修复 |
| DirectX | `%WINDIR%\System32`/`SysWOW64` 下 83 个旧 DLL | 修复包覆盖的部分缺失 → 可修复；`d3dcompiler_44..47` 不在 Jun2010 内 → 仅提示不可自动修 |
| .NET | 卸载项 DisplayName | 匹配 Desktop Runtime / .NET Runtime / ASP.NET Core；只提示不自动装 |
| 系统服务 | `HKLM\SYSTEM\CurrentControlSet\Services\<name>\Start` + `sc query` | 白名单 8 项；disabled/未运行 → 可修复（只改启动类型+启动，不删服务） |
| 网络 | 系统代理注册表、`hosts` 文件、Tcpip Interfaces | 代理启用/hosts 非默认映射 → 可修复（先备份）；DNS 只展示 |
| 游戏库 | Steam registry+vdf+acf、Epic manifests、Ubisoft/EA 注册表、WeGame 目录启发 | 列名字/平台/路径/是否存在 |

## 4. 修复项与安全设计

| id | 动作 | 管理员 | 重启 | 回滚方式 |
|---|---|---|---|---|
| `vcredist` | 官方 `vc_redist.{x64,x86}.exe` + `/install /quiet /norestart` | 是 | 否 | 控制面板卸载（备份库记录 SHA/URL） |
| `directx` | 官方 `directx_Jun2010_redist.exe` 自解压 → `DXSETUP.exe /silent` | 是 | 否 | 控制面板卸载 DirectX 运行库 |
| `services` | `sc config <name> start= demand`（仅 disabled 时）+ `sc start` | 是 | 否 | 恢复原 Start 值 |
| `net-flush` | `ipconfig /flushdns` | 是 | 否 | 无需回滚（安全） |
| `net-reset` | 备份 winsock catalog → `netsh winsock reset` + `netsh int ip reset` | 是 | **是** | 不可完全回滚（高风险，需 `--i-understand-network-reset`） |
| `proxy-reset` | 备份 `Internet Settings` 代理值 → `ProxyEnable=0` | 否 | 否 | 恢复注册表值 |
| `hosts-restore` | 备份 hosts 文件 → 注释掉非默认映射行 | 是 | 否 | 拷回备份文件 |

**执行流程（Executor）**：
1. `normalize_repair_id` → 取 Plan（管理员/重启/风险/steps）；
2. 非 dry-run 时要求管理员，否则抛 `NeedElevation`（CLI 自动 `ShellExecuteW("runas")` 重启；GUI 弹窗询问）；
3. 交互确认（CLI 需 `--yes` 跳过；GUI 走确认对话框）；
4. 安装包解析优先级：`--offline-dir` 文件 → 本地缓存 → 官方下载；执行前计算 SHA-256 + Authenticode 状态（非 Valid 默认拒绝，除非 `--allow-unpinned`）；
5. 每个写操作先 `_record()` 写备份库；再执行；结果分 `executed/skipped/failed` 返回；
6. **dry-run 全程零写盘**：不建备份库、不下载、不改注册表/服务/文件（selftest 与单元测试覆盖）。

## 5. 备份与回滚

- SQLite 表 `operations(id, ts, kind, target, before, after, status, note)`；
- `kind`：`registry`（before=值快照，含 REG_BINARY base64）、`service`（before=原 Start/State）、`file`（before=备份路径）、`installer`/`network`（记录 URL/SHA/命令）；
- `rollback --last` / `--op <id>`：按 kind 恢复 before；成功标记 `rolled_back`；
- `installer`/`network` 类型不自动回滚（卸载/网络重置需人工判断），CLI 会明确提示。

## 6. 错误处理

- 单个检测项/单平台扫描失败不影响整体（try/except 包裹，写入 findings `detect-error`）；
- 下载失败给出 `--offline-dir` / `--proxy` 建议；
- 子进程统一经 `core.run()`，返回 `CommandResult`，超时/缺失命令有明确 rc。

## 7. 扩展点（后续）

主窗口通过 `ui.py` 的左侧导航切换环境与选品工作区，嵌入 `market.py` 的 MonitorPanel。
监控页面由 PAGE_TITLES、PAGE_HINTS 和 pages 注册，内部 Notebook 在嵌入模式下隐藏标签。
兼容入口 MonitorWindow 保留直接打开工作台的能力。
`shopping.py` 提供固定回环 API 客户端和结果面板。
耗时请求在后台线程执行，结果通过 queue/after 回到 Tk 主线程；
请求期间管理按钮禁用，关闭窗口取消排队的界面回调。
本机监控服务保留独立的虚拟环境、持久化数据和任务进程。

2026-11-03 增量：`settings.py` 集中声明 23 个可选 HKCU DWORD 偏好与只读系统状态；`Executor` 为每个选项生成独立 plan、校验已读值与备份快照一致，并沿用 registry 类型回滚。`game_checks.py` 用只读 mmap 解析有界 PE 数据并有界遍历游戏目录；`game_discovery.py` 从明确平台/清单补充游戏发现。CLI 与 GUI 共用同一组检测和执行入口，GUI 后台结果继续通过 queue/after 更新主线程。当前实现范围与历史差距的处置见 [ALIGNMENT_STATUS](ALIGNMENT_STATUS.md)。

2026-11-08 增量：`boost.py` 声明 GameBoost 的 4 个注册表目标（游戏模式 / 关闭 GameDVR / 关闭应用捕获 / HAGS）与电源方案只读状态，`detect_boost()` 产出信息级 finding，仅在有待调整项时挂 `game-boost` 入口；`repair._do_game_boost` 复用 `power_scheme` 备份流程并逐项 `_apply_boost_target`（只改已存在 DWORD、快照一致才写、写后读回）。GUI 工具栏「游戏加速」与「修复选中项」共用 `_start_repair(rid)` 的确认/提权/备份路径。该组合刻意不创建还原点、不生成撤销脚本、不执行 `reg import`。

- 新检测项：在 `detect.py` 加函数并挂进 `detect()`；
- 新修复项：在 `repair.py` 加 `Plan` + `_do_<id>` 方法，`rollback` 支持新 kind；
- 新平台：在 `detect.scan_*` 增加解析器（纯函数便于单元测试）。
