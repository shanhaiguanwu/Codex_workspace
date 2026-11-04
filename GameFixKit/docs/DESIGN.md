# DESIGN — GameFixKit 设计说明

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

2026-11-03 增量：`settings.py` 集中声明 23 个可选 HKCU DWORD 偏好与只读系统状态；`Executor` 为每个选项生成独立 plan、校验已读值与备份快照一致，并沿用 registry 类型回滚。`game_checks.py` 用只读 mmap 解析有界 PE 数据并有界遍历游戏目录；`game_discovery.py` 从明确平台/清单补充游戏发现。CLI 与 GUI 共用同一组检测和执行入口，GUI 后台结果继续通过 queue/after 更新主线程。当前实现范围与历史差距的处置见 [ALIGNMENT_STATUS](ALIGNMENT_STATUS.md)。

- 新检测项：在 `detect.py` 加函数并挂进 `detect()`；
- 新修复项：在 `repair.py` 加 `Plan` + `_do_<id>` 方法，`rollback` 支持新 kind；
- 新平台：在 `detect.scan_*` 增加解析器（纯函数便于单元测试）。
