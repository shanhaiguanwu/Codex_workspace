# RepairMaster 功能对齐审计（2026-11-03）

> 本文件是首次审计的历史基线。后续修复、可执行设置及未解决的证据问题，以 [当前对齐状态](ALIGNMENT_STATUS.md) 为准；下列“未修复/缺失”保留首次发现时的状态，避免覆盖历史证据。

## 结论与范围

**GameFixKit 尚未与 RepairMaster 完整对齐。** 当前是 7 个修复计划的安全版运行环境 MVP，同名分类不代表检测条件、修复范围或结果一致。

按用户要求排除外接设备/打印机：device_fix、printer_fix 不做业务分析；鼠标、设备亲和性、消息信号中断、网卡硬件卸载不纳入待实现清单。已有基础音频/DCOM 服务不删除，DirectX 的 XInput DLL 仍属于游戏运行库。账号、支付、遥测和通用 AI Agent 不属于游戏修复对齐目标。

本轮建立**可追踪的差距基线**，并修复审计发现的 dry-run 写盘问题；未把缺失项标作已经实现。

## 1. 当前样本与证据

| 样本 | 字节数 | SHA-256 |
|---|---:|---|
| RepairMaster.exe | 34466832 | `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52` |
| BmOptimizer.vmp.exe | 14286864 | `90f2e04f601a7ce36efb23bdf653af5bf03b3b951a76736cd8e9df6f770caf53` |
| LogicLib.dll | 735248 | `22a27fb9490f736196e29b254c98c92d9305e5cb084c73884f43b8a9c11550ee` |
| BMFixAgent.7z | 51385005 | `e022f24754086f891d84581465193ac4ec13604b43ed0581172bc9d65ddb5977` |

- REA 主程序资源 Evidence：ev_0e86d7851d34985b6b4f0c3665c7b7c69d734f8d939aec736ddfb7d3fd76ea30。
- REA 优化器资源 Evidence：ev_8595dd8c3d6bf4635115569fc303373ba2a698f055e4a4f51dcba7b7499f40cc。
- [原始 REA Evidence](evidence/repairmaster-rea-2026-11-03.json)。
- [逐文件哈希、规则与优化载荷清单](evidence/repairmaster-inventory-2026-11-03.json)。

REA 确认 RepairMaster.exe 为 x86 PE。ZIPRES/IDR_ZIPRES 文件偏移 **10316180**，长度 **23442328**，SHA-256 **7bf2ebd17621c8632ffa1a38a5fc09e79482bd5c390ee5856d9e8eb8943110c0**。按该范围用标准库 zipfile 内存读取，得到 **465 个条目**。

82 个 .data 包括 **81 个 scripts/*.data + ops_release/metadata.data**，不能全算 Lua。81 脚本为 40 检测 + 40 修复 + global；各嵌套 ZIP 中 Lua 与 A:\A_workspace\REA-RepairMaster\lua\out 对应文件逐字节比较，**81/81 一致**。旧常量池因此可以绑定当前样本；旧报告中的推断不会因此升级为执行观察。

排除设备/打印机的 44 个脚本后，保留 **36 个业务脚本（18 对）+ global**。network/optimize/slowly 有 **64 个完整字面 fixitem ID（5+36+23）**，其中 3 个设备相关设置单独排除。运行库/DLL 的动态拼接 ID 和任务循环不在这 64 项分母内。

ops_release 实际为 **33 对 apply/revert（66 个 .bin）**，纠正旧报告“35 对”。全部带 HDO1 前缀，文件长度均为偏移 4 的小端 uint32 加 104；这不能证明算法、真实动作或回滚有效性。metadata.data 是带加密标志的 ZIP，未尝试破解。

## 2. 模块对照

| 目标能力 | GameFixKit 现状 | 对齐缺口 |
|---|---|---|
| VC++ 2005–2022/v14，x86/x64 | 卸载项分类，vcredist 只安装 v14 | 历史版本只有年份汇总，缺逐版本/架构判定和安全来源修复 |
| DirectX/XAudio/XInput/XACT DLL | detect_directx + 官方 Jun2010 计划 | 清单不等价；双架构检测及安装包覆盖承诺存在问题，见 §3 |
| UCRT/MSXML/XNA/GFWL/OpenAL/PhysX/Java/.NET | 部分 .NET 卸载项、系统摘要 | 多数识别/版本/适用性缺失；不能把所有旧组件缺失当故障 |
| 静态代理 | ProxyEnable 检测/设 0 | 未覆盖 PAC 与 Connections 设置，不能宣称完全清除代理 |
| DHCP/固定 IP | 仅 NameServer 摘要 | 缺 IP 来源、EnableDHCP、活动接口判断及恢复 |
| DNS | 列静态 DNS、net-flush | 缺接口级配置与回滚；ping 延迟不能证明解析速度 |
| Winsock/IP 重置 | net-reset + 显式 flag + 二次确认 | 操作重叠，完整流程不等价；继续标注不可完全回滚 |
| 网络发现 | 无 | 原脚本文件操作路径及宿主完整作用未确认，不照搬 |
| 网络基础服务 | 白名单部分覆盖 EventSystem | Netman/iphlpsvc/RasMan/netprofm 未纳入；按需停止不等于故障 |
| 设置优化 | 无独立检测/修复 | 36 字面规则多数缺失，许多属于外观/偏好而非游戏故障 |
| 卡顿优化 | 空间/重启提示、部分服务 | 23 字面规则与任务循环多数缺失，无性能收益实测 |
| 专项优化 | 无 | 33 对载荷尚未解码，只能确认标签和资源，见 §5 |
| 游戏发现 | Steam/Epic/Ubisoft/EA/WeGame | 旧证据另有 Rail、卸载项回退、UWP/AppModel；native 调用链未重建 |
| 游戏专项工具/规则/优化与还原 | 只有游戏列表 | XML 确有入口，但“1000+工具”仅为宣传文案，未证明实际规则数；game_scan_info 未解码 |
| 备份/回滚 | SQLite + 注册表/服务/文件恢复 | 目标 global 有 opthistory SQL，目标完整撤销链未知，文件名不是成功回滚证据 |

本轮核对了 ZIPRES 的 main_window.xml、game_detail.xml、AllToolsHost.xml、optimize_detail.xml 和 zh-cn.xml：确认运行库、DirectX、系统环境、网络、设置、卡顿、游戏专项及优化/启动/还原入口。入口可见不证明全部可执行，也不构成访问远端私有接口的依据。

## 3. 本项目问题清单

| 优先级 | 代码位置 | 已确认问题 | 本轮处置 |
|---|---|---|---|
| P0 | Executor、日志/路径、rollback、CLI rollback --list | 干跑建日志目录；回滚预览可能建 DB，旧测试只断言 DB 不存在 | **已修复**；所有计划与回滚预览零写盘回归，见 VERIFICATION |
| P1 | detect._dll_present | System32 或 SysWOW64 任一存在即通过，掩盖另一架构缺失；未处理 32 位进程重定向 | 未修复，需按 OS/进程/游戏架构建模 |
| P1 | catalog.DIRECTX_NOT_COVERED | 仅排除 d3dcompiler_44..47，其它 Windows 随附组件可能仍被承诺由 Jun2010 补齐 | 未修复，需核对官方包实际文件，禁止猜测来源 |
| P1 | detect.detect_dotnet | 普通 .NET/ASP.NET Runtime 也会把“.NET 桌面运行时”标 OK | 未修复，需区分运行时类别/版本/架构 |
| P1 | detect_network / _do_proxy_reset | PAC 未纳入判定，重置只关 ProxyEnable | 未修复，仍是部分代理覆盖 |
| P1 | Executor._resolve_installer | --offline-dir 缺包回退缓存/下载，与 README“不联网”承诺不符 | 未修复，离线模式应缺包报错 |
| P2 | detect.detect_network | 无 NameServer 即称“全部为 DHCP”，未看 IP 来源/IPv6/活动接口 | 未修复，应收窄文案或取真实配置 |
| P2 | detect.detect_network | hosts 读失败 WARN 后仍追加“无非默认映射”的 OK | 未修复，应区分未知与正常 |

未修复项不能计为已对齐。本轮没有引入新的系统写操作；只收紧预览的副作用。

## 4. Lua 字面规则清单

“部分”仅指能力/动作重叠；“缺失”指没有对应独立规则；“排除”指设备范围。名称来自目标常量，**不是已验证故障、实际可达分支或收益**。完整脚本来源与字节摘要见 JSON 清单。

| 模块 | fixitem | 常量名称 | 状态 |
|---|---|---|---|
| network_fix | `fixdhcp` | 网络中IPV4使用固定IP，不可上网 | 缺失 |
| network_fix | `netfind` | 开启网络发现 | 缺失 |
| network_fix | `resetproxy` | 电脑已启用代理 | 部分 |
| network_fix | `resetwinsock` | 通过重置网络修复无法上网问题 | 部分 |
| network_fix | `fixdns` | 上网缓慢可通过选择较快的DNS提升上网体验 | 缺失 |
| optimize_fix | `系统路径设置` | 优化系统路径设置 | 缺失 |
| optimize_fix | `websitlrec` | 关闭网站访问记录权限，保护上网隐私。 | 缺失 |
| optimize_fix | `wintrackapp` | 关闭跟踪应用启动，读取应用使用数据等权限，避免隐私泄露 | 缺失 |
| optimize_fix | `appadidperm` | 关闭广告ID使用权限，避免个性化广告追踪 | 缺失 |
| optimize_fix | `taskbarweather` | 关闭任务栏天气资讯插件 | 缺失 |
| optimize_fix | `fixexplorer` | 任务栏无异常 | 缺失 |
| optimize_fix | `Cortana` | 关闭Cortana功能 | 缺失 |
| optimize_fix | `cwindowlnk` | 禁用windows lnk | 排除 |
| optimize_fix | `taskviewicon` | 关闭任务视图图标 | 缺失 |
| optimize_fix | `startmenul` | 优化开始图标位置为左侧 | 缺失 |
| optimize_fix | `notifareaicon` | 恢复通知区域所有图标 | 缺失 |
| optimize_fix | `fixicon` | 去除桌面图标的“小箭头”标识 | 缺失 |
| optimize_fix | `fixicontxt` | 去除图标“快捷方式”字样 | 缺失 |
| optimize_fix | `mycomputer` | 修复“此电脑”图标异常 | 缺失 |
| optimize_fix | `connectnet` | 修复“网络”图标异常 | 缺失 |
| optimize_fix | `trashcanicon` | 修复“回收站”图标异常 | 缺失 |
| optimize_fix | `fixdskicnhide` | 恢复被隐藏的桌面图标 | 缺失 |
| optimize_fix | `startmenutype` | 优化win11开始菜单设置，默认显示所有应用 | 缺失 |
| optimize_fix | `rkeymenu` | 切换右键菜单为 Win10 全展开样式，提升操作效率 | 缺失 |
| optimize_fix | `explorerview` | 开启文件预览 | 缺失 |
| optimize_fix | `showhidefolder` | 显示被隐藏的文件或文件夹 | 缺失 |
| optimize_fix | `HideFileExt` | 显示文件扩展名 | 缺失 |
| optimize_fix | `56fix` | 关闭U盘自动播放 | 排除 |
| optimize_fix | `disprocomass` | 优化程序兼容性服务，减少旧程序弹窗干扰 | 缺失 |
| optimize_fix | `lsadpromo` | 优化锁屏推荐服务，关闭广告与内容推广 | 缺失 |
| optimize_fix | `smstartrec` | 优化开始菜单服务，关闭内容推荐干扰 | 缺失 |
| optimize_fix | `upwelwinexp` | 优化系统提示服务，关闭更新后的欢迎界面 | 缺失 |
| optimize_fix | `notifromapps` | 优化通知服务，关闭应用弹窗干扰 | 缺失 |
| optimize_fix | `winrecon` | 优化提示建议服务，停止系统使用建议推送 | 缺失 |
| optimize_fix | `expadon` | 优化资源管理器服务，去除文件窗口中的推广内容 | 缺失 |
| optimize_fix | `odbkpalert` | 优化云备份提示服务，关闭备份推荐弹窗 | 缺失 |
| optimize_fix | `dooptoff` | 优化更新传输服务，减少网络带宽占用 | 缺失 |
| optimize_fix | `languagefix` | 优化语言设置服务，修复程序乱码问题 | 缺失 |
| optimize_fix | `offautoupdrv` | 优化驱动更新服务，防止自动安装冲突驱动 | 排除 |
| optimize_fix | `iesafecheck` | 优化浏览器安全服务，提升下载内容安全性检查能力 | 缺失 |
| optimize_fix | `gamemodoff` | 优化游戏模式服务，防止资源自动调配干扰正常使用 | 缺失 |
| slowly_fix | `DontOfferThroughWUAU` | 自动检测系统环境，增强系统安全 | 缺失 |
| slowly_fix | `ConsentStore` | 限制应用定位权限，减少后台占用 | 缺失 |
| slowly_fix | `doreport` | 优化错误报告机制，降低系统资源占用 | 缺失 |
| slowly_fix | `nolowdiskspacechecks` | 优化磁盘读写方式，提升磁盘性能 | 缺失 |
| slowly_fix | `desktoplivepreview` | 优化桌面效果，切换窗口更顺畅 | 缺失 |
| slowly_fix | `autorestartshell` | 优化资源管理器崩溃重启机制，提升系统稳定性 | 缺失 |
| slowly_fix | `remoteregaccess` | 优化注册表访问，提升系统安全性 | 缺失 |
| slowly_fix | `aedebugauto` | 关闭电脑调试功能，减少系统资源消耗 | 缺失 |
| slowly_fix | `closenonedrivesync` | 禁用后台同步，降低资源占用 | 缺失 |
| slowly_fix | `openBootOptimizeFunction` | 启用磁盘整理程序，加快开机及文件加载速度Dfrg | 缺失 |
| slowly_fix | `optimizationFileSystem` | 优化文件系统结构，提升数据读取效率 | 缺失 |
| slowly_fix | `cpufenpeiziyuan` | 调整系统资源分配策略，保障程序流畅运行 | 缺失 |
| slowly_fix | `shutdownautoclose` | 启用进程强制结束机制，提升系统关机效率 | 缺失 |
| slowly_fix | `hungapptimeoutfun` | 优化应用响应时间，提升系统操作体验 | 缺失 |
| slowly_fix | `iopagelocklimit` | 优化系统配置，释放更多可用内存 | 缺失 |
| slowly_fix | `Tunedoptimalperformance` | 开启最佳响应模式，全面提升系统运行效率 | 缺失 |
| slowly_fix | `Detectingnetworkservice` | 系统服务正常 | 部分 |
| slowly_fix | `HighPerformancePowerSolutions` | 已设置高性能电源方案 | 缺失 |
| slowly_fix | `TurnoffAllowbackgroundapps` | 关闭后台运行进程，减少系统负担 | 缺失 |
| slowly_fix | `Turnoffautomaticdiskoptimisation` | 关闭优化任务，避免高峰期占用磁盘 | 缺失 |
| slowly_fix | `Turnofftaskbarweather` | 关闭后台运行的插件，确保系统运行顺畅 | 缺失 |
| slowly_fix | `NVIDIADesktopRightClickOptimisation` | NVIDIA桌面右键面板可能导致桌面卡死，如出现卡死建议优化 | 缺失 |
| slowly_fix | `edgebrowserresidentclose` | 关闭部分系统常驻进程，降低CPU使用 | 缺失 |

解释边界：

- choice=3fixitem= 等目标串存在分隔符缺失；只提取字面 ID，不假设宿主成功解析。
- system/dll/game 的规则由字符串拼接，不能据这 64 个 ID 推算全部功能数。
- slowly_sdjs 通过循环枚举任务；不展开设备内容，也不实现批量禁用计划任务。
- DontOfferThroughWUAU 涉及恶意软件删除工具策略，不触碰安全软件。
- NVIDIADesktopRightClickOptimisation 的旧常量包含改 ACL / 删键，明确不照搬。
- shutdownautoclose 涉及强制结束应用，有未保存数据丢失风险，不作为通用优化默认执行。
- 其它“缺失”项仍需版本适用性、实际判据、失败处理与回滚验收；不是照抄目标脚本的实施指令。

## 5. 33 对专项载荷

标签取自同一 ZIPRES 的 zh-cn.xml，并以 ID 对应 apply/revert 文件。**未解码载荷，未证明其真实 API、注册表写入、条件、回滚或性能收益；GameFixKit 均未实现。**

| 资源 ID | 声明功能 | 处理 |
|---|---|---|
| `BA3iRV167Cw4` | 优化网络性能 | 未解码，先核实 |
| `BM4LwJ5R95Jj` | 优化集成的英特尔GPU | 未解码，先核实 |
| `c80eOomhtZ0b` | 优化Radeon控制面板设置 | 未解码，先核实 |
| `cfTQ5wyHkhUX` | 禁用Windows游戏栏 | 未解码，先核实 |
| `cPR2Xd3otCnq` | 优化图形展示延迟 | 未解码，先核实 |
| `dJ6ked6RNg2j` | 禁用 VBS 和 Hyper-V | 不纳入自动修复 |
| `ee5f9Kf8HqO9` | 禁用Windows服务 | 未解码，先核实 |
| `eigRihpL4zIh` | 恢复传统启动菜单 | 未解码，先核实 |
| `eujQNPckJ528` | 禁用Windows Defender | 不纳入自动修复 |
| `GmENQNmBiQQQ` | 设置视觉效果以提高性能 | 未解码，先核实 |
| `hrLbuVGjy3Qb` | 启用现代Windows内存管理 | 未解码，先核实 |
| `IblEsgTjopQW` | 禁用浏览器硬件加速 | 未解码，先核实 |
| `IQlzkA45RREL` | 优化Windows资源管理器 | 未解码，先核实 |
| `jfZUbelAjgbx` | 禁用休眠 | 未解码，先核实 |
| `jh8P3TS8RlPm` | 禁用动态中断引导 | 未解码，先核实 |
| `JYoNZ2MNg7Nt` | 优化存储和内存 | 未解码，先核实 |
| `NwJhRblbKVp1` | 禁用Superfetch（Sysmain） | 未解码，先核实 |
| `oBY409HXW27Q` | 禁用 OneDrive | 未解码，先核实 |
| `PsawglO5BDF0` | 优化NVIDIA性能 | 未解码，先核实 |
| `puLmzTLNzeo8` | 禁用大发送卸载 | 排除设备范围 |
| `QuxXAjadzrlN` | 启用旧版NVIDIA锐化 | 未解码，先核实 |
| `sf8e3svzeRcP` | 优化鼠标 | 排除设备范围 |
| `sGYwUQ0HeRkk` | 减少Windows后台活动 | 含任务声明，禁止照搬 |
| `sPqAZA6x4fZU` | 优化消息信号中断 | 排除设备范围 |
| `u6w2vdyd1dWt` | 禁用缓解措施 | 不纳入自动修复 |
| `v6nS2IPNIQ6P` | 禁用Xbox | 未解码，先核实 |
| `VTdsEuH8c2aA` | 优化设备亲和性 | 排除设备范围 |
| `W91Su4RbifsF` | 增强NVIDIA隐私 | 未解码，先核实 |
| `wb3BPCsseQZA` | 优化浏览器背景 | 未解码，先核实 |
| `ygyrHPYKTpEJ` | 优化帧率和输入延迟 | 未解码，先核实 |
| `yS4CuIgA1Pko` | 优化AMD GPU设置 | 未解码，先核实 |
| `yxXsSutE4tA1` | 启用最大性能电源模式 | 未解码，先核实 |
| `ZKdZuQljeDI6` | 禁用全屏优化 | 未解码，先核实 |

禁用 Defender、禁用缓解措施、关闭 VBS 等不纳入追求对齐的自动执行目标。禁计划任务、改 ACL、删键/服务、触碰安全软件继续禁止。电源、分页、系统启动项若未来纳入，须先确定备份/回滚或不可逆边界，不能套用普通设置项的安全级别。

## 6. 完成对齐的验收顺序

1. **正确性优先**：修 §3 P1/P2，每项留下能暴露错误的回归，保留 scan 顶层 JSON 契约。
2. **运行环境**：逐版本/架构识别 VC++、Desktop Runtime、DirectX 及额外组件；按游戏实际需求提示。只用 catalog 中核实的官方 HTTPS 或用户离线包，不向系统目录复制未知 DLL。
3. **网络**：接口级 DHCP/DNS/PAC 只读报告先行；新增写值必须接 _record 和 rollback。固定 IP、VPN、代理本身不等于故障。
4. **设置/卡顿**：先报告状态，区分偏好、兼容性和性能建议；可验证且可回滚的项才独立 plan。安全边界排除项明确“不做”，不算已覆盖。
5. **游戏专项**：建立可验证的每游戏规则、输入和预期结果；优先平台完整性指引、依赖和崩溃证据。私有规则、账号、计费和 AI Agent 不复制。
6. **验证**：unittest、本机回环 HTTP、只读 scan、7 计划干跑、selftest 9/9、GUI smoke；真实安装/重置另行在明确授权的隔离验收环境进行。

每条“已覆盖”须有：目标证据、本项目入口、适用系统/架构、错误处理、涉及写入时的备份/回滚以及测试。当前不能宣称“100% 对齐”。

## 7. 分析限制

- REA 6.7.0 资源工具可用；Ghidra/IDA/Kuna 未配置，Hopper 不支持 Windows。未安装/更改引擎配置，未重新反编译 native C++。
- Lua 为字节一致的历史常量/调试信息级证据，未建立完整控制流。字符串存在不等于分支可达。
- HDO1 的 104 字节开销是结构观察，不是算法识别；metadata 加密标志不代表成功解密。
- 未启动目标主程序、优化器或 Agent；未执行真实修复/优化/驱动/卸载，也未请求远端私有 API。
- 设备文件仅计入全量完整性清单，不展开其行为、不纳入功能覆盖率。
- 不给统一百分比：脚本、字面 ID、优化载荷和远端游戏工具不是同一个分母。

