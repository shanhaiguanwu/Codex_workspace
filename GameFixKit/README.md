# GameFixKit — Windows 个人工作台

> 从「暴喵修复匠」逆向分析（`A:\A_workspace\REA-RepairMaster`）提炼出的**安全版**个人工具：
> 只做**可观测、可回滚、需显式确认**的检测与修复；**不**静默下载执行、**不**删杀软/注册表键、**不**批量禁用系统计划任务。

## 它解决什么

游戏打不开 / 报 `d3dx9_xx.dll 缺失` / `0xc000007b` / 卡顿 / 声音异常 / 网络登录失败时，通常是**运行库缺失、DirectX 旧组件缺失、系统服务被停用、网络栈异常**。本工具：

1. **体检**（只读）：按架构检查 VC++/DirectX，区分 Desktop/.NET/ASP.NET Runtime，列出 MSXML/XNA/OpenAL/PhysX/Java 等可选依赖、核心网络服务、代理/PAC/hosts/接口 DHCP 与 DNS、设置偏好和电源/分页状态；缺少可选旧组件不直接等于故障；
2. **游戏库与专项检查**（只读）：Steam / Epic / Ubisoft / EA(Origin) / WeGame，补充 Rail、明确平台卸载项和旧版 GameExplorer 包；`game-check` 读取指定游戏目录的 PE 架构/导入依赖线索，并给出平台完整性验证指引；
3. **修复**（每一步显式确认 + 先备份 + 可回滚）：
   - 缺失的 VC++ 运行库（官方 `vc_redist` 安装包，静默安装）；
   - DirectX 旧组件（官方 `directx_Jun2010_redist`，静默安装）；
   - 核心服务启动（备份原启动类型，可回滚）；
   - `ipconfig /flushdns`（安全）；
   - `netsh winsock reset` / `netsh int ip reset`（**需重启、高风险，需显式 flag**）；
   - 代理重置（备份原值，可回滚）、hosts 异常行修复（先备份原文件）；
   - 37 项设置偏好（`setting-*`）：单独选择、只改已有且类型匹配的白名单值，支持 DWORD、REG_SZ 和快捷方式命名的 REG_BINARY；含错误报告、OneDrive 同步、自动调试、隐藏旧 Cortana 按钮和应用定位权限。HKLM 项需要管理员，写入后读回复核，不把偏好当成游戏故障；
   - `power-high-performance`：可选切换高性能电源方案，先备份原方案 GUID，检查退出码并复核结果，支持回滚；可能增加耗电和发热，不创建缺失方案，不保证 FPS 收益；
4. **备份与回滚**：所有写操作落 `%LOCALAPPDATA%\GameFixKit\backup.db`（SQLite），支持一键回滚。

## 二手选品

环境体检和闲鱼选品现在并列显示在同一个主窗口中。
左侧进入「环境体检与修复」可以检查游戏运行环境；进入「选品结果」
或「监控任务」可以管理闲鱼选品。切换页面会保留编辑内容和已加载结果。

本机需要已部署 ai-goofish-monitor，服务仅绑定 127.0.0.1:8000。
在软件内点击「启动服务」，可以启动项目目录中已有的原生部署，
再通过「检查连接」确认状态。服务日志保存在 GameFixKit 日志目录。
启动服务会恢复监控端已有定时任务。

首次使用时，先进入「闲鱼账号」导入登录态，再到「监控任务」
创建搜索词为 `RTX 4070 SUPER` 的任务，并填写价格和筛选条件。
采集结果会出现在「选品结果」中。

- **选品结果**支持结果集切换、分页、AI/关键词推荐筛选、隐藏商品筛选、推荐理由、
  商品及卖家完整记录、价格统计与每日趋势、隐藏/恢复/过期标记和屏蔽词。
  支持按采集时间、发布时间、价格或关键词命中数升降序排列，导出当前页或全部筛选结果 CSV、
  下载原始 JSONL，以及确认后删除结果集。图片在商品原页查看。
  点击「读取价格趋势」可查看每日均价/中位价曲线和中文统计，点选日期或用方向键查看具体价格；
  小窗下可「展开价格曲线」。缺失价格显示为暂无并断线，切换结果集会清除旧曲线。
- **监控任务**支持新建、编辑、删除、手动启停、关键词/AI 模式、预算、地区、
  发布时间、采集页数、账号绑定和 Cron 定时规则。AI 新任务会生成标准并显示生成状态。
  运行概况显示运行中/已启用任务数、结果集、累计商品和推荐数量，以及最近活动。
  「刷新状态」只读更新统计和任务运行状态，保留未保存编辑；断线或接口不兼容时提示统计可能过期。
  当前页可每 15 秒自动刷新，并从任务概况跳到对应结果。编辑 AI 需求会先确认模型费用再重新生成标准。
- **闲鱼账号**支持导入、读取、编辑、新建与删除 JSON 登录态，管理默认登录态和查看配置状态，
  以及用选中账号新建固定账号任务。闲鱼登录本身在浏览器完成；登录态编辑区包含敏感内容。
- **模型、通知、账号与代理轮换**均可在软件内读取、保存。模型和通知支持显式连接测试，
  密钥留空保留现有值，勾选「清除」并保存才会清除。
  通知可测试全部已配置渠道或单独指定渠道。
- **日志与提示词**支持按任务查看增量日志、每 2 秒自动刷新、读取更早日志和确认后清空日志，
  以及打开和保存提示词文件。日志显示限制为最近约 20 万字符，避免界面无限增长。

窗口优先展示 RTX 4070 SUPER 结果集。选择商品可查看理由并打开闲鱼商品原页。
管理请求均发送到本机监控服务；启动采集、启用定时任务和测试外部连接前会提示确认。

长表单支持滚动与键盘遍历。任务只显示当前筛选模式需要的分析字段。
重新读取、切换任务或退出软件可能丢弃编辑时，会提示确认。
请求进行中会显示进度并暂时禁用相关编辑控件。
产品约定记录在 [PRODUCT.md](PRODUCT.md)，后续页面开发遵循
[设计说明](docs/DESIGN.md) 中的导航、样式、状态与验证规则。
与原项目的业务接口及呈现差异见 [闲鱼功能对照](docs/MARKET_PARITY.md)。

## 安全边界（设计约束）

- 修复安装包只来自**官方固定 URL**（微软 `aka.ms` / `download.microsoft.com`），并在执行前显示/校验 SHA-256 与 Authenticode 签名；选品导出只从本机监控 API 读取数据，在用户选择的位置保存，不执行下载内容；
- 不联网执行"未知来源"的 EXE；安装包已在本机时走 `--offline-dir`，不联网；
- 不删除注册表键、不改 ACL、不禁用系统计划任务、不碰杀毒软件；
- 高危动作（网络栈重置）单独 flag + 二次确认 + 明确告知需重启；
- 所有系统修改先记录 before 状态到备份库；注册表/文件可逐条回滚，电源恢复原方案 GUID 并复核，服务恢复原启动类型（不强制停止已启动服务）；安装器与网络栈重置不自动撤销。一次修复可能有多条记录，完整撤销需按 ID 倒序回滚全部相关记录。
- 外接设备、打印机、安全软件、计划任务禁用不在本轮实现范围。设置选项不承诺 FPS 收益；网络重置的二次确认不能被 `--yes` 跳过。
- 代理重置支持手动代理、显式 PAC 及已验证 `0x3c/0x46` 默认/旧连接标志；未知结构拒绝修改，WinHTTP、命名拨号连接及管理策略不改动。
- 定位权限是机器级可选偏好，可能影响地图、自动时区及查找设备等功能，不保证阻断所有推测定位；旧 Cortana 按钮设置不等于禁用助手。设置回滚核对备份中有原值的项目，复核失败保留记录可重试。

## 快速开始

```powershell
cd D:\Projects\OpenSource\GameFixKit

# 1) 只读体检（不需要管理员）
python -m gamefixkit scan
python -m gamefixkit games
python -m gamefixkit game-check "D:\Games\MyGame" --store Steam --json

# 2) 看可用的修复项与风险
python -m gamefixkit plan

# 3) 先干跑（不做任何修改）
python -m gamefixkit repair vcredist --dry-run
python -m gamefixkit repair proxy-reset --dry-run

# 4) 真正修复（需要管理员，会自动请求提权）
python -m gamefixkit repair vcredist --yes
python -m gamefixkit repair services --yes
python -m gamefixkit repair proxy-reset --yes

# 5) 回滚
python -m gamefixkit rollback --list
python -m gamefixkit rollback --last

# 6) 图形界面
python -m gamefixkit gui          # 或双击 run_gui.cmd
```

## 目录结构

```
GameFixKit/
├── gamefixkit/            # 源码（纯标准库：tkinter/sqlite3/ctypes/urllib）
│   ├── catalog.py         # 官方下载源、DLL 清单、服务白名单
│   ├── core.py            # 路径/日志/提权/注册表/备份库/下载/验签
│   ├── detect.py          # 只读检测（运行库/DX/.NET/服务/网络/游戏库/系统）
│   ├── repair.py          # 修复计划 + 执行 + 回滚
│   ├── cli.py             # 命令行
│   └── ui.py              # tkinter 图形界面
├── tests/                 # unittest（含本地 HTTP 服务器离线测试）
├── tools/                 # 诊断工具（minidump 解析 / PE 字节 / AVX-512 探针 / CS2 修复脚本）
├── docs/                  # DESIGN / SECURITY / VERIFICATION / ROADMAP / 案例
└── run_gui.cmd            # 双击启动 GUI
```

## 状态

- 与 RepairMaster 的逐项对照见 [功能对齐审计](docs/REPAIRMASTER_PARITY.md)（2026-11-03，排除外接设备/打印机）；当前仍有明确缺口，不能视为完整功能对齐。
- 本轮实现和剩余证据边界见 [当前对齐状态](docs/ALIGNMENT_STATUS.md)，首次审计的缺口表是历史基线。
- 版本：**0.1.0（MVP）**
- 已验证：只读体检/游戏库/plan/干跑/备份回滚/下载器/GUI 冒烟（见 `docs/VERIFICATION.md`）
- 未验证：真实安装 VC++/DirectX 包、真实网络栈重置（会改系统，留给用户在知情时手动执行）

## 许可

个人使用项目；官方安装包版权归 Microsoft 所有，本工具只做下载/调用，不重新分发。
