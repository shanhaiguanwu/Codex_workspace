# 当前对齐状态（2026-11-03）

> 2026-11-04 更新：完整回归已达 122 项全部通过，自检 9/9。本地 DLL 检查提供潜在架构不匹配线索，CLR/AnyCPU 保持不确定，最多读取 64 个本地依赖并缓存；自动发现拒绝 UNC，显式 game-check 可由用户选择路径。下载流式大小限制与失败清理已补齐。以下未完成项仍保持未完成。

## 当前结论

2026-11-09：页面文件下次启动配置、指定接口IPv4自动DNS、保留源的桌面复制迁移已接入CLI，统一先快照/专用flag/确认/持久备份/写后复核及独立回滚确认，见[38号集成记录](evidence/38-configuration-integration-2026-11-09.md)。只支持可完整核对的配置与新目标；冲突保留备份，不声称运行态或任意用户文件变更能自动撤销。当前代码还包含独立游戏加速入口，实际plan数量以CLI plan为准，历史数字不代表本轮总数。

2026-11-08 后续实现：接入隐藏旧Cortana按钮、机器级应用定位偏好，并为所有设置及有原值的注册表回滚加入读回复核，见[34号记录](evidence/34-remaining-actions-implementation-2026-11-08.md)。页面文件因完整恢复证据不足保持只读，安全分析见[32号报告](evidence/32-pagefile-safety-analysis-2026-11-08.md)。

2026-11-08 实现更新：已接入高性能电源切换（原GUID持久备份、退出码/回读复核、精确回滚）和6个错误报告/同步/自动调试设置，见[31号验收记录](evidence/31-rea-actions-implementation-2026-11-08.md)。这是实际动作增量，仍不等于受保护载荷和远端规则已对齐。

2026-11-08 后续范围：用户要求继续分析设备/打印机以外的功能。当前安装主程序已更新为1.6.1.210（新SHA以[26号续查索引](evidence/26-rea-non-device-analysis-2026-11-08.md)为准）；81个Lua与66个HDO1载荷摘要虽与旧清单相同，native地址、宿主语义及变化的UI/缓存不能直接外推。27–30号报告继续记录设置/卡顿、游戏专项、运行库及精简native分析；本轮仍只增加证据，不增加实现或对齐数量。

2026-11-08 只读续查：补齐网络 Lua 调用点、33 对专项载荷的资源说明/封装、备份辅助函数的返回值处理，见 [续查索引](evidence/21-rea-function-analysis-2026-11-08.md)。网络发现所选修复入口没有 CALL，DNS 择优是 ping 比较，备份返回值未作为所见调用者的写入门槛；这些是目标分析结论，不新增本工具实现或对齐数量。宿主外层行为及 HDO1 明文仍保持未知。

2026-11-04 第二轮：新增六个独立写入计划（网站语言权限、任务栏资讯偏好及策略、快捷方式命名、Edge 后台及启动增强），每项支持备份、干跑和回滚；不是把原先的只读项改个标签。Edge 两项和任务栏机器策略需要管理员。任务栏/快捷方式不执行目标请求的 Explorer 重启，因此只算部分动作覆盖。精确参数、静态分析局限和验收见本轮证据。

快捷方式另有证据边界：Lua 将字符串 00,00,00,00 以类型码 REG_BINARY 传给宿主，宿主的转换实现未验证。本工具明确写四个零字节并支持精确回滚，仅提供可选命名偏好，不声称已证明与宿主输出等价。本轮完整回归为124项全绿、自检9/9；15/16/17/18号证据分别保存REA身份、Lua调用事实、动作处置和测试结果。

首次报告列出的已确认代码问题已修复；现有 **49 个独立修复计划（11 项基础/电源/配置 + 37 个可选设置 + 1 个游戏加速组合）**、按架构运行环境、接口网络报告、游戏发现和指定目录专项检查。外接设备/打印机不新增检测或修复；已有基础音频/DCOM/PnP 服务保留。

**仍不能宣称与 RepairMaster 完整功能对齐。** 只读观察、修复动作、排除和未验证分别记账；不把查看状态冒充等价修复，也不把 mock 测试全绿等同真实系统修复已验收。受保护载荷、远端规则与少量检测判据仍缺证据。

首次基线见 [REPAIRMASTER_PARITY](REPAIRMASTER_PARITY.md)，本文件记录当前实现。

## 已修复的确认问题

| 问题 | 当前实现 |
|---|---|
| 干跑创建日志/缓存/DB | 纯路径、控制台 logger、只读 SQLite；计划与回滚预览无业务写盘 |
| DLL 架构互相掩盖 | 分 x86/x64；32 位进程用 Sysnative；不把 ARM64 原生组件当 x64 |
| Jun2010 覆盖承诺错误 | Windows/SDK 组件分开，包括 XInput1_4、XAudio2_8/9；不替换系统 DLL |
| 其它 Runtime 冒充 Desktop | 区分类别、版本、架构，另列 Framework |
| PAC/连接标志遗漏 | 验证全部连接数据后备份，关闭代理/PAC/自动发现、启用 DIRECT，保留其余字节 |
| 离线缺包回退联网 | 立即失败，不回退缓存或下载；真实安装仍验签 |
| 空 NameServer 误判 DHCP | 逐接口 EnableDHCP/NameServer/DhcpNameServer，不推断活动连接 |
| hosts 读失败又报正常 | 分支分离；原始字节备份/回滚及保留行尾，拒绝宽字符 BOM |
| 手动停止服务被当故障 | INFO；UNKNOWN 不建议修复，仅禁用或明确停止的自动服务提供修复 |
| 高风险确认可被 --yes 跳过 | 额外 flag + 强制二次确认；查询/保存目录失败中止重置 |
| 分协议代理破坏下载 | 按目标协议选择、校验，不隐式继承环境代理 |
| 游戏先无限枚举再限额 | 读取下一条前检查 4096 上限，限制 64 EXE/3 层，跳过链接/联接 |

## 安全能力增量

- 历史 VC++ 逐版本/架构、Desktop/.NET/ASP.NET、Framework、MSXML/XNA/OpenAL/PhysX/Java/GFWL/AppLocale/Silverlight、UCRT/Vulkan/媒体文件只读清单。不把未识别可选旧组件当故障，不自动安装过时产品。
- 11 项基础/网络服务，Spooler 不再属于白名单，没有新增打印机/蓝牙/HID/驱动修复。
- 37 个已有且类型匹配的白名单偏好（含需管理员的 HKLM 策略、REG_SZ 和快捷方式 REG_BINARY），各有 plan、当前值、影响说明；快照不一致拒绝写入，全部接入 _record、写回复核和registry rollback。23 个额外设置状态覆盖区域/桌面、兼容性、调度/分页、电源和浏览器等；电源另有独立可回滚动作。
- Rail/Tencent 明确游戏注册项、平台卸载项回退、显式 GameExplorer 包声明；现代 UWP 缺游戏分类时保守遗漏，不猜普通应用、不改 WindowsApps ACL。
- CLI game-check 和 GUI“游戏专项”：只读 PE 架构/普通导入与运行库线索、平台完整性验证引导，不执行游戏或声称替代平台文件验证。

## 64 个字面规则的当前处置

这不是所有功能的分母，不含动态运行库分支、任务循环和远端游戏工具。“修复”表示已有对应安全入口，并不保证目标所有条件/效果相同；“只读”不能算动作已对齐。

| 模块 | ID | 处置 | 实现/限制 |
|---|---|---|---|
| network_fix | `fixdhcp` | 只读 | net-dns：逐接口 DHCP；不自动改变地址/断开网络 |
| network_fix | `netfind` | 只读 | setting-netfind：仅观察，不等价于目标写操作 |
| network_fix | `resetproxy` | 修复 | proxy-reset：手动/PAC/已支持连接标志，按原值回滚 |
| network_fix | `resetwinsock` | 修复 | net-reset：显式 flag + 强制二次确认；不可完全撤销 |
| network_fix | `fixdns` | 只读 | net-dns / net-flush：配置与缓存；不按 ping 选 DNS |
| optimize_fix | `系统路径设置` | 只读 | setting-系统路径设置：仅观察，不等价于目标写操作 |
| optimize_fix | `websitlrec` | 写动作 | setting-websitlrec：已有 DWORD=1，备份/回滚 |
| optimize_fix | `wintrackapp` | 修复 | setting-wintrackapp：仅已有 DWORD，可选偏好 |
| optimize_fix | `appadidperm` | 修复 | setting-appadidperm：仅已有 DWORD，可选偏好 |
| optimize_fix | `taskbarweather` | 部分动作 | setting-taskbarweather 与 setting-taskbarweather-policy：两处值；不执行目标 Explorer 重启 |
| optimize_fix | `fixexplorer` | 排除宿主动作 | Lua 仅检查 explorer.exe 并请求 Reexplorer；不实现进程重启，native 回调未知 |
| optimize_fix | `Cortana` | 部分动作 | setting-cortana：隐藏已有HKCU ShowCortanaButton，不禁用助手，不自动重启Explorer；AllowCortana另只读观察 |
| optimize_fix | `cwindowlnk` | 排除 | 用户排除：设备/笔输入 |
| optimize_fix | `taskviewicon` | 修复 | setting-taskviewicon：仅已有 DWORD，可选偏好 |
| optimize_fix | `startmenul` | 修复 | setting-startmenul：仅已有 DWORD，可选偏好 |
| optimize_fix | `notifareaicon` | 修复 | setting-notifareaicon：仅已有 DWORD，可选偏好 |
| optimize_fix | `fixicon` | 只读 | setting-fixicon：仅观察，不等价于目标写操作 |
| optimize_fix | `fixicontxt` | 部分动作 | setting-fixicontxt：link 四个零字节；只影响新快捷方式，不重启 Explorer或重命名现有文件 |
| optimize_fix | `mycomputer` | 修复 | setting-mycomputer：仅已有 DWORD，可选偏好 |
| optimize_fix | `connectnet` | 修复 | setting-connectnet：仅已有 DWORD，可选偏好 |
| optimize_fix | `trashcanicon` | 修复 | setting-trashcanicon：仅已有 DWORD，可选偏好 |
| optimize_fix | `fixdskicnhide` | 修复 | setting-fixdskicnhide：仅已有 DWORD，可选偏好 |
| optimize_fix | `startmenutype` | 只读 | setting-startmenutype：仅观察，不等价于目标写操作 |
| optimize_fix | `rkeymenu` | 只读 | setting-rkeymenu：仅观察，不等价于目标写操作 |
| optimize_fix | `explorerview` | 修复 | setting-explorerview：仅已有 DWORD，可选偏好 |
| optimize_fix | `showhidefolder` | 修复 | setting-showhidefolder：仅已有 DWORD，可选偏好 |
| optimize_fix | `HideFileExt` | 修复 | setting-hidefileext：仅已有 DWORD，可选偏好 |
| optimize_fix | `56fix` | 排除 | 用户排除：外接存储设备 |
| optimize_fix | `disprocomass` | 只读 | setting-disprocomass：仅观察，不等价于目标写操作 |
| optimize_fix | `lsadpromo` | 修复 | setting-lsadpromo：仅已有 DWORD，可选偏好 |
| optimize_fix | `smstartrec` | 修复 | setting-smstartrec：仅已有 DWORD，可选偏好 |
| optimize_fix | `upwelwinexp` | 修复 | setting-upwelwinexp：仅已有 DWORD，可选偏好 |
| optimize_fix | `notifromapps` | 修复 | setting-notifromapps：仅已有 DWORD，可选偏好 |
| optimize_fix | `winrecon` | 修复 | setting-winrecon：仅已有 DWORD，可选偏好 |
| optimize_fix | `expadon` | 修复 | setting-expadon：仅已有 DWORD，可选偏好 |
| optimize_fix | `odbkpalert` | 修复 | setting-odbkpalert：仅已有 DWORD，可选偏好 |
| optimize_fix | `dooptoff` | 只读 | setting-dooptoff：仅观察，不等价于目标写操作 |
| optimize_fix | `languagefix` | 只读 | setting-languagefix：仅观察，不等价于目标写操作 |
| optimize_fix | `offautoupdrv` | 排除 | 用户排除：设备驱动更新 |
| optimize_fix | `iesafecheck` | 只读 | setting-iesafecheck：仅观察，不等价于目标写操作 |
| optimize_fix | `gamemodoff` | 修复 | setting-gamemodoff：仅已有 DWORD，可选偏好 |
| slowly_fix | `DontOfferThroughWUAU` | 排除 | 不碰安全软件策略 |
| slowly_fix | `ConsentStore` | 写动作 | setting-consentstore：已有HKLM location\Value字符串Deny，备份、读回复核与精确回滚，不保证所有定位方式被禁用 |
| slowly_fix | `doreport` | 写动作 | setting-doreport / setting-doreport-ui：已有PCHealth DWORD分别改为0，备份/回滚，不自动重启 |
| slowly_fix | `nolowdiskspacechecks` | 只读 | setting-nolowdiskspacechecks：仅观察，不等价于目标写操作 |
| slowly_fix | `desktoplivepreview` | 修复 | setting-desktoplivepreview：仅已有 DWORD，可选偏好 |
| slowly_fix | `autorestartshell` | 只读 | setting-autorestartshell：仅观察，不等价于目标写操作 |
| slowly_fix | `remoteregaccess` | 只读 | setting-remoteregaccess：仅观察，不等价于目标写操作 |
| slowly_fix | `aedebugauto` | 写动作 | setting-aedebugauto：已有REG_SZ改为字符串0，精确类型备份/回滚 |
| slowly_fix | `closenonedrivesync` | 写动作 | setting-closenonedrivesync：已有HKLM DWORD改为1，不删除文件，提示同步影响 |
| slowly_fix | `openBootOptimizeFunction` | 只读 | setting-openBootOptimizeFunction：仅观察，不等价于目标写操作 |
| slowly_fix | `optimizationFileSystem` | 只读 | setting-optimizationFileSystem：仅观察，不等价于目标写操作 |
| slowly_fix | `cpufenpeiziyuan` | 只读 | setting-cpufenpeiziyuan：仅观察，不等价于目标写操作 |
| slowly_fix | `shutdownautoclose` | 只读 | setting-shutdownautoclose：仅观察，不等价于目标写操作 |
| slowly_fix | `hungapptimeoutfun` | 只读 | setting-hungapptimeoutfun：仅观察，不等价于目标写操作 |
| slowly_fix | `iopagelocklimit` | 只读 | setting-iopagelocklimit：仅观察，不等价于目标写操作 |
| slowly_fix | `Tunedoptimalperformance` | 修复 | setting-tunedoptimalperformance：仅已有 DWORD，可选偏好 |
| slowly_fix | `Detectingnetworkservice` | 修复 | services：11 项白名单；仅禁用/已停止的自动服务 |
| slowly_fix | `HighPerformancePowerSolutions` | 写动作 | power-high-performance：原GUID备份、切换复核和回滚，不自动重启 |
| slowly_fix | `TurnoffAllowbackgroundapps` | 修复 | setting-turnoffallowbackgroundapps：仅已有 DWORD，可选偏好 |
| slowly_fix | `Turnoffautomaticdiskoptimisation` | 排除 | 目标涉及禁用维护任务，不自动执行 |
| slowly_fix | `Turnofftaskbarweather` | 只读 | setting-taskbarweather：资讯偏好 |
| slowly_fix | `NVIDIADesktopRightClickOptimisation` | 排除 | 目标含改 ACL/删键，禁止复制 |
| slowly_fix | `edgebrowserresidentclose` | 写动作 | setting-edgebrowserresidentclose 与 setting-edge-startup：两处已有 HKLM DWORD；管理员，未验证真实策略生效 |

## 可选设置入口

始终标为 INFO 偏好/兼容性试验，不算系统故障。值缺失、类型未知、已为所选值时跳过；部分设置需要用户重新登录/手动应用，不自动重启进程，也不承诺 FPS 收益。

| 计划 ID | 作用 |
|---|---|
| `setting-hidefileext` | 显示文件扩展名 |
| `setting-showhidefolder` | 显示隐藏文件 |
| `setting-explorerview` | 启用文件预览处理程序 |
| `setting-wintrackapp` | 关闭应用启动跟踪 |
| `setting-appadidperm` | 关闭广告标识 |
| `setting-lsadpromo` | 关闭锁屏推荐 |
| `setting-smstartrec` | 关闭开始菜单内容推荐 |
| `setting-upwelwinexp` | 关闭 Windows 欢迎内容 |
| `setting-winrecon` | 关闭 Windows 使用建议 |
| `setting-expadon` | 关闭资源管理器提供商通知 |
| `setting-notifromapps` | 关闭应用通知 |
| `setting-odbkpalert` | 关闭 OneDrive 桌面通知 |
| `setting-gamemodoff` | 关闭游戏模式（兼容性试验） |
| `setting-taskviewicon` | 隐藏任务视图入口 |
| `setting-startmenul` | 任务栏左对齐 |
| `setting-notifareaicon` | 显示通知区域图标 |
| `setting-fixdskicnhide` | 显示桌面图标 |
| `setting-mycomputer` | 显示此电脑图标 |
| `setting-connectnet` | 显示网络图标 |
| `setting-trashcanicon` | 显示回收站图标 |
| `setting-turnoffallowbackgroundapps` | 限制后台应用 |
| `setting-tunedoptimalperformance` | 视觉效果选择性能优先 |
| `setting-desktoplivepreview` | 关闭桌面透视预览 |
| `setting-websitlrec` | 禁止网站读取 Windows 语言列表 |
| `setting-taskbarweather` | 隐藏 Windows 10 任务栏资讯 |
| `setting-edgebrowserresidentclose` | 禁止 Edge 关闭后继续后台运行 |
| `setting-edge-startup` | 关闭 Edge 启动增强 |
| `setting-taskbarweather-policy` | 关闭 Windows 10 任务栏资讯策略 |
| `setting-fixicontxt` | 不为新建快捷方式添加名称前缀 |
| `setting-closenonedrivesync` | 禁止OneDrive同步（影响文件同步） |
| `setting-aedebugauto` | 关闭自动启动事后调试器 |
| `setting-doreport` / `setting-doreport-ui` | 旧版错误报告发送/界面 |
| `setting-disreport-legacy-policy` / `setting-disreport` | 旧版/Windows错误报告策略 |
| `setting-cortana` | 隐藏旧Cortana任务栏按钮 |
| `setting-consentstore` | 机器级应用定位权限偏好 |

## 尚未完成的部分

1. **33 对 HDO1 专项载荷**：REA 更深静态调查单独留证；未知真实写入和撤销语义时不能照搬 GPU、调度、网络或内存优化。设备相关按用户要求排除；Defender、缓解措施、VBS 等不纳入自动执行。
2. **远端专项规则**：本地入口和“1000+”文案不能证明实际内容；未调用私有接口、未复制脚本/密钥，未实现未证实的自动游戏专项修复。
3. **DHCP/DNS 动作**：新增dns-auto对指定DHCP接口恢复IPv4自动DNS，保存原来源/顺序/存储表示并可回滚；静态IP、IPv6、批量切换或ping选DNS不实现，未知来源拒绝。
4. **其它设置/卡顿动作**：设置已有部分独立动作，自动页面文件配置及严格新目标桌面复制已接入；旧调度参数、任意覆盖式文件迁移仍不实现。Lua的Reexplorer通知不自动执行，native回调未验证。新配置入口有明确准入限制，不等于目标全部条件和行为对齐。
5. **回滚**：完整撤销可能要按 ID 倒序回滚多条记录；服务只恢复启动类型，不强制停止。安装器/网络栈重置不自动撤销，DirectX 不承诺控制面板完整卸载。
6. **真实效果**：自动化未执行真实安装/服务/代理/hosts/网络重置；新增系统动作使用 fake registry、文件 fixture 和 mock，真实只读扫描和 CLI/GUI 冒烟单独验证。

## 证据与资料

执行结果见 [VERIFICATION](VERIFICATION.md)，逐规则状态见 [实现清单](evidence/10-implementation-scope-2026-11-03.json)。

- [Jun2010](https://www.microsoft.com/en-us/download/details.aspx?id=8109)、[XInput](https://learn.microsoft.com/en-us/windows/win32/xinput/xinput-versions)、[XAudio2](https://learn.microsoft.com/en-us/windows/win32/xaudio2/xaudio2-versions)、[WOW64](https://learn.microsoft.com/en-us/windows/win32/winprog64/file-system-redirector)。
- [Desktop Runtime](https://learn.microsoft.com/en-us/dotnet/core/install/windows)、[Framework 检测](https://learn.microsoft.com/en-us/dotnet/framework/install/how-to-determine-which-versions-are-installed)。
- [微软连接数据参考](https://github.com/microsoft/referencesource/blob/main/System/net/System/Net/_RegBlobWebProxyDataBuilder.cs)、[WinINET 标志](https://learn.microsoft.com/en-us/windows/win32/api/wininet/ns-wininet-internet_per_conn_optionw)。
- [文件夹选项](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-gppref/a6ca3a17-1971-4b22-bf3b-e1a5d5c50fca)、[Windows 设置状态](https://learn.microsoft.com/en-us/windows/apps/develop/settings/settings-windows-11)、[PE 格式](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)、[GameExplorer 边界](https://learn.microsoft.com/en-us/uwp/schemas/appxpackage/appxmanifestschema/element-gameexplorer)。

