# GameFixKit — 个人使用的游戏运行环境体检与修复工具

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
   - 29 项设置偏好（`setting-*`）：单独选择、只改已有且类型匹配的白名单值，支持 DWORD 和快捷方式命名的 REG_BINARY，不自动创建未知设置；Edge 后台/启动增强和任务栏机器策略需要管理员，不把偏好当成游戏故障；
4. **备份与回滚**：所有写操作落 `%LOCALAPPDATA%\GameFixKit\backup.db`（SQLite），支持一键回滚。

## 二手选品

在本机独立运行 ai-goofish-monitor，并将其 Compose 端口映射设为
`127.0.0.1:8000:8000`。在监控后台创建搜索词为 `RTX 4070 SUPER`
的任务，可按预算设置价格上限。任务产生结果后，打开 GameFixKit 工具栏的
「二手选品」。窗口会优先打开该示例结果集，也可切换到其他品类的结果集。
选择商品可查看推荐或筛选理由，点击「打开商品原页」可在浏览器查看闲鱼页面。

GameFixKit 只向本机监控服务发送结果查询，任务与账号设置在监控后台管理。

## 安全边界（设计约束）

- 所有下载只来自**官方固定 URL**（微软 `aka.ms` / `download.microsoft.com`），并在执行前显示/校验 SHA-256 与 Authenticode 签名；
- 不联网执行"未知来源"的 EXE；安装包已在本机时走 `--offline-dir`，不联网；
- 不删除注册表键、不改 ACL、不禁用系统计划任务、不碰杀毒软件；
- 高危动作（网络栈重置）单独 flag + 二次确认 + 明确告知需重启；
- 所有系统修改先记录 before 状态到备份库；注册表/文件可逐条回滚，服务恢复原启动类型（不强制停止已启动服务）；安装器与网络栈重置不自动撤销。一次修复可能有多条记录，完整撤销需按 ID 倒序回滚全部相关记录。
- 外接设备、打印机、安全软件、计划任务禁用不在本轮实现范围。设置选项不承诺 FPS 收益；网络重置的二次确认不能被 `--yes` 跳过。
- 代理重置支持手动代理、显式 PAC 及已验证 `0x3c/0x46` 默认/旧连接标志；未知结构拒绝修改，WinHTTP、命名拨号连接及管理策略不改动。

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
