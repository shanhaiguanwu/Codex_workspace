# 2026-11-04：剩余设置动作的 Lua 静态调用点复核

本轮只读；未执行 RepairMaster、Lua、安装器或任何系统修复；未复制目标脚本正文、密钥或私有接口实现。父任务实现动作的依据是本表的参数事实，不能据此宣称真实效果已验证。

## 身份与方法

- REA inspect_pe_resources 重新读取当前 `A:\Program Files\RepairMaster\RepairMaster.exe`，SHA-256 `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`，大小 34466832。
- Evidence ID：`ev_0e86d7851d34985b6b4f0c3665c7b7c69d734f8d939aec736ddfb7d3fd76ea30`；导出见 `15-rea-round2-2026-11-04.json`。REA 资源事实与下列 analyst-derived Lua 事实是不同证据层次。
- ZIPRES 文件偏移 10316180，大小 23442328，SHA-256 `7bf2ebd17621c8632ffa1a38a5fc09e79482bd5c390ee5856d9e8eb8943110c0`。通过标准库在内存读取 ZIPRES 与嵌套 .data，四个所选 .luac 与旧解析输入逐字节一致（表后列 SHA）。
- 复用历史 `luac_tool.mjs` 的纯字节解析函数，仅解析数据；按 [Lua 5.4 官方指令布局](https://www.lua.org/source/5.4/lopcodes.h.html) 分离 7-bit opcode/A/B/C/k/Bx，跟踪 LOADK、LOADI、MOVE、GETTABUP、SETTABUP 到 CALL 的常量参数。未构造或调用目标 VM/宿主函数。PC 均为零起始。
- 下表为明确 CALL 位置可恢复的参数，而非仅搜索常量池。对分支可达性、宿主 SetValue/通知回调实际效果仍保持未知。

## 动作调用点

| 文件 / Proto 原行范围 | PC | 宿主调用参数事实 | 实现/对齐边界 |
|---|---:|---|---|
| optimize_fix_process-3 / 111–130 | 32 | SetValue：HKCU\Control Panel\International\User Profile；HttpAcceptLanguageOptOut；整数 1；类型整数 4 | 可实现已有 DWORD 的显式偏好写值和精确回滚；其含义是语言列表选择，不是访问历史清理 |
| optimize_fix_process-4 / 167–205 | 53 | SetValue：HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Feeds；EnableFeeds；0；4 | 目标天气动作第一处机器策略写入，不能因只实现下一行便宣称完整动作对齐 |
| 同上 | 65 | SetValue：HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Feeds；ShellFeedsTaskbarViewMode；2；4 | 可以作为独立用户天气入口偏好；若不改 HKLM 策略及不发送重启通知，必须标为部分动作，且策略可能覆盖偏好 |
| 同上 | 93 | E_NotifyCommonMsg：Reexplorer、重启桌面 | 目标请求宿主重启资源管理器；宿主回调未反编译，不等于观察到进程重启 |
| optimize_fix_process-5 / 101–125 | 37 | SetValue：HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer；link；字符串 00,00,00,00；类型整数 3 | 宿主接收 REG_BINARY 类型码但参数是字符串；未证明宿主转换规则，不能仅据此认定最终四个零字节 |
| 同上 | 62 | E_NotifyCommonMsg：Reexplorer、重启桌面 | 仍有通知/应用过程未验证 |
| slowly_fix_process / 418–432 | 30 | SetValue：HKCU\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon；autorestartshell；1；4 | 实际目标是 HKCU，不是常见机器 Winlogon 配置；写入可恢复，但 Windows 是否消费此用户值未证实，不宜标作有效自动恢复修复 |
| slowly_fix_process / 525–542 | 21 | SetValue：HKLM\SOFTWARE\Policies\Microsoft\Edge；BackgroundModeEnabled；0；4 | 真实机器策略写入，需要管理员；已有值/支持类型才修改并备份，须说明可能影响所有用户/浏览器重启生效 |
| 同上 | 33 | SetValue：同一 Edge 路径；StartupBoostEnabled；0；4 | 与上一行共同构成目标 Edge 后台动作；两值均实现才算动作集合覆盖，依然无运行效果证明 |

类型整数 4 与 Windows REG_DWORD 对应；3 为 REG_BINARY。它们是宿主调用的字面参数，宿主如何处理错误、转换值以及策略最终生效仍不是本轮观察。

## fixexplorer 的判据与动作

`optimize_fix_check-4` 的检测 Proto（原行 11–160）包含针对 `explorer.exe` 的 E_ProcessExist 调用及其结果分支，报告串为 fixexplorer；不是一个通用注册表任务栏错误判据。

进一步定位：PC53 取 E_ProcessExist，PC54 装载 explorer.exe，PC55 CALL 返回两个值，分别保存到 r1/r2；PC59 为 EQI（r1 与 0），PC60 JMP 目标 71。因此只有 r1==0 时继续判断。PC62 为 EQK（r2 与常量 K24=true），r2=true 走 PC65 的“任务栏无异常”，否则由 PC63 跳到 PC68/69 的“修复任务栏展示异常”；r1!=0 跳过这两条上报。宿主函数返回值的实际约定仍未观察，但此 Lua 分支关系已从指令确定。

`optimize_fix_process-4` 的修复 Proto（原行 208–213）在 PC11 调用 `E_NotifyCommonMsg(Reexplorer, 重启桌面)`，后续仅构造结果上报/日志；该小函数没有 SetValue 调用。由此可将未知缩小到“请求宿主重启 Explorer”，但完整宿主处理、失败路径和恢复不可知。不能用任意 registry 改值替代并计为该动作已对齐。

## 选定 Lua 输入摘要

| ZIPRES 内路径（均前缀 scripts/，后缀 .data） | 内层 .luac SHA-256 |
|---|---|
| optimize_fix/optimize_fix_process-3 | 0f140f4355693458bcb2b50c610d65ff8f6e97718a6b0088b8131307acd94a37 |
| optimize_fix/optimize_fix_process-4 | 6de7d6c0876644f2e34f5f49ebb7c5251c04d97963e6f85528e9417ca18d5076 |
| optimize_fix/optimize_fix_process-5 | ba07013e3a521767baa2d2952bd7f5c7064549f67f6986bccf0c1963c76583c5 |
| slowly_fix/slowly_fix_process | ac5953bc2d69c8eaff3e4d09077802f417acb8dbc3bf093eb1d8665beb9774dd |

结论：websitlrec 与两项 Edge 策略有明确 DWORD 写值调用依据；HKCU 天气入口只能算目标动作的一个子步骤。fixicontxt 的宿主二进制转换、HKCU AutoRestartShell 的效果、Explorer 通知宿主行为以及 HDO1/远端规则仍未验证。只读观察不计作修复动作。
