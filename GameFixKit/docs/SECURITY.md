# SECURITY — 安全边界与威胁模型

二手选品由用户打开窗口后发起，只向 `127.0.0.1:8000` 发送结果 GET 请求，
直连且不跟随重定向。监控服务应绑定回环地址。用户点击商品原页时，仅允许打开
`goofish.com` 或 `www.goofish.com` 的 HTTPS 链接。

## 1. 本工具**不做**什么（硬约束）

| 禁止行为 | 原因 |
|---|---|
| 静默下载并执行非官方来源 EXE | 供应链风险（原分析软件就存在此面，本工具**不复制**） |
| 删除注册表键 / 改 ACL | 不可逆且易被滥用；本工具只改值且先备份 |
| 批量禁用 Windows 计划任务 / 停安全服务 | 削弱系统可维护性与安全性 |
| 触碰杀毒/安全软件 | 越界且可能违法/违反许可 |
| 后台/隐藏执行 | 所有修复都在用户确认后、日志可查 |
| 未经确认执行网络栈重置 | 高风险，需 `--i-understand-network-reset` |
| 写系统目录之外的用户文件 | 运行时文件只写 `%LOCALAPPDATA%\GameFixKit` |

## 2. 信任链

1. **来源**：安装包 URL 硬编码在 `catalog.py`，全部 `https://` 官方域名（`aka.ms` / `download.microsoft.com`）；
2. **完整性**：下载后计算 SHA-256 并显示；可在 `catalog.PINNED_SHA256` 固定校验（默认空，首次人工核对后可填）；
3. **签名**：执行前用 `Get-AuthenticodeSignature` 检查 Authenticode；非 `Valid` 默认中止（`--allow-unpinned` 可显式放行）；
4. **离线模式**：`--offline-dir` 使用用户自备安装包，不联网（仍做 SHA/签名提示）。

## 3. 权限模型

- 只读体检：**不需要**管理员；
- 修复项：`vcredist` / `directx` / `services` / `net-flush` / `net-reset` / `hosts-restore` 需要管理员，CLI 自动 `runas` 提权（UAC 由系统确认）；`proxy-reset` 仅写 HKCU，不需要管理员；
- 提权后仍逐项确认（`--yes` 只跳过交互，不跳过备份/校验）。
- `setting-*` 只改静态白名单内已有且类型匹配的值（DWORD；快捷方式 link 为 REG_BINARY）。HKLM Edge 后台/启动增强及 Windows Feeds 策略必须管理员；其余为 HKCU。先复核快照与读取值一致，再记录备份，不改安全软件/设备/打印机。读取不到或类型不支持就跳过，不自动创建键值。二进制前后值以 base64 保存，回滚还原精确类型/字节，不重启或终止 Explorer/Edge。
- `net-reset` 必须显式 flag，并再次交互确认；`--yes` 无法跳过这个高风险确认。GUI 不执行带额外 flag 的高风险计划。无法读取或保存重置前 Winsock 目录时，不执行重置。

## 4. 备份与可审计

- 所有写操作落 `%LOCALAPPDATA%\GameFixKit\backup.db`；
- 日志落 `%LOCALAPPDATA%\GameFixKit\logs\gamefixkit-YYYYMMDD.log`；
- 回滚命令：`python -m gamefixkit rollback --list / --last / --op <id>`。
- 一次修复可能写多条记录（例如代理主设置与 Connections）；完整撤销须按 ID 倒序逐条回滚相关全部记录。服务只恢复启动类型，不强制停服务；安装器和网络栈重置不支持自动撤销。
- 代理 Connections 仅解析已验证 `0x3c/0x46` 前缀及长度受限的 UTF-8 字段，拒绝未知/损坏结构；保留标志以外所有字节，只关闭代理/PAC/自动发现并启用 DIRECT。不改 WinHTTP、命名拨号连接和系统策略；应用可能需手动重启。
- hosts 备份保留原始字节，注释时保留原编码字节和行尾；UTF-16/UTF-32 BOM 拒绝自动修复。干跑使用只输出控制台的日志、纯路径解析和只读 SQLite，不创建运行目录或备份库、不下载、不执行修复或验签进程。

## 5. 风险清单（用户可见）

| 修复项 | 等级 | 不可逆部分 |
|---|---|---|
| `directx` / `vcredist` 安装 | 中 | 不支持自动撤销；VC++ 可按官方卸载机制处理；DirectX 旧组件不能承诺由控制面板完整卸载 |
| `services` 改启动类型 | 中 | 可回滚（原值已记录） |
| `proxy-reset` | 低 | 可回滚 |
| `hosts-restore` | 中 | 可回滚（原文件备份） |
| `net-flush` | 无 | 无需回滚 |
| `net-reset` | **高** | winsock/TCP-IP 重置不可逆（自定义网络配置/VPN 规则可能丢失），需重启 |

## 6. 已知限制

- 不校验安装包的**版本**是否与系统匹配（靠官方安装器自身判断）；
- .NET 运行时只提示不自动安装（不同游戏版本需求不同，避免误装）；
- DirectX SDK 组件（`d3dcompiler_44..47` 等）缺失时只提示，不提供下载（来源与版本复杂）；
- 网络下载依赖本机网络/代理；官方源不可达时请用 `--offline-dir`。
- `--offline-dir` 缺包、路径是目录或非文件时立即失败，不回退缓存或联网；已有离线包仍校验 SHA/签名。安装器下载解析 WinINET 分协议代理，不继承隐藏环境代理。
- `game-check` 不执行 PE、不模拟系统加载器、不验证平台完整文件清单；遍历限制 4096 条目、64 EXE、3 层，符号链接/目录联接跳过，未完整检查时明确报告。UWP 只采信明确游戏声明，不给未知应用猜分类，不更改 WindowsApps 权限。
