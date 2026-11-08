# RepairMaster 设置、卡顿优化与计划任务功能复核（2026-11-08）

只读静态分析；不运行目标、Lua、系统命令或任何优化。不分析设备/打印机业务，不移植本报告描述的动作。本轮只增加文档，未修改应用代码；涉及计划任务、删除键和安全设置的描述是目标功能事实，不是 GameFixKit 的实现建议。

## 1. 本轮样本已更新，不能沿用旧 PE 地址

重新执行 REA `inspect_pe_resources` 得到当前主程序：

- 路径：`A:\Program Files\RepairMaster\RepairMaster.exe`。
- 大小：35,161,616 字节；SHA-256 `b6eabbde9168db50465cdd3d89db8ef85173bfb3bb40bf8b01dc41fc6e03ecf5`。
- Evidence：`ev_af75e04d7af659f35f4bd09f89b4b398ff51de35177a7e0d2e3a3653815d396e`；资源覆盖 complete。
- ZIPRES：文件偏移 10,335,636，长度 24,116,816，SHA-256 `8592829bcdd4af8ade0fd8fe66a41030fa51c58015af1caa2c3a53707776679a`。

它与先前 34,466,832 字节、SHA `1f794afe…` 的样本不同。本轮从新 ZIPRES 重新读取 optimize_fix、slowly_fix 两类共 20 个嵌套 Lua，逐字节比较历史 `A:\A_workspace\REA-RepairMaster\lua\out` 对应输入：**20/20 完全一致，0 个改变**，独立 assert 通过。故本报告的选定 Lua 事实可绑定新样本，但不能把旧 native 地址或全部程序行为自动迁移到新版。

复用历史 `luac_tool.mjs` 的纯 ZIP/Lua 字节解析定义；只解析数据，不执行目标 VM/宿主。以下 Proto、PC 和参数事实是 analyst-derived 静态分析，不是执行观察。Proto 编号为解析树零起始，行号来自调试元数据，PC 为函数内零起始指令序号。直线寄存器跟踪仅用于定位调用参数，涉及循环/分支的结论另核对指令；动态迭代项不按直线常量传播结果冒充常量。

| 选定 Lua | SHA-256 |
|---|---|
| optimize_fix_process | `e37b583370ba36bb95834e54d937b88daa852a15685aec73f4c6ad590c68cd50` |
| optimize_fix_process-2 | `63386be09bb70eff72cc003cb8949103fb220c3c229bbc6a865fca50840078c2` |
| slowly_fix_process | `ac5953bc2d69c8eaff3e4d09077802f417acb8dbc3bf093eb1d8665beb9774dd` |
| slowly_sdjs_check | `a73ef47e5a9f49e7955cd58612b166b15e56a96b2a5d3ffa64a649e2e2ef98f3` |
| slowly_sdjs_process | `47ebd2afd90aa5a01bf37d87c9f36a3180f3aeef2be6573b8b7cab998684f85b` |

## 2. 入口与检测性质

slowly_fix_process 主块把 Proto 0.0 注册为 Process，把后续闭包注册为具名动作。Process 使用 `E_getfixlist` 得到选择项后分派；本轮确认其中对 doreport、aedebugauto、closenonedrivesync、cpufenpeiziyuan、iopagelocklimit、CheckingVirtualMemory、HighPerformancePowerSolutions、Turnoffautomaticdiskoptimisation 的调用 PC 分别为 131、216、233、301、318、403、420、437。因此这些闭包不是仅在常量池出现的名称。

所选 slowly_fix_check 主 Scan（Proto 0.0，原行 11–579）确有注册表读取、服务读取和电源查询，不应整体描述为“等待后伪造检测”。例如 PC934 请求 `powercfg /getactivescheme`，PC941/951 分别查找“高性能”和“High Performance”；PC1053 读取磁盘优化 fTaskEnabled，再分支上报。

但该 Scan 未发现 CheckingVirtualMemory 对应常量或页面文件查询；尾部调用的 Scan1（原行 582–584）没有 CALL。因而目前不能把“设置自动管理页面文件”动作的存在解释成“已经检测了物理内存、页文件大小、磁盘空间并算出最优值”。

## 3. 计划任务：实际枚举与禁用请求，成功上报未检查返回值

slowly_sdjs_check 的 Scan（Proto 0.0，原行 13–206）PC370 调用 `E_GetPlanTasksAsync()`，字节码 B=1，无显式参数。随后：

- PC395/398 将模板任务名称转为小写并去掉空白/标点等字符；PC411/414 对程序名做同类处理。
- 通过返回表迭代，PC425/431 检查状态文本 ready/running，随后用 contains 做任务名称和程序名匹配。模板名字不是“当前系统一定存在该任务”的证据，宿主返回表字段语义仍需 native 证据。
- PC507/521 根据匹配标记上报“正常，无须优化”或“禁止”条目，并把组合信息放入 fixitem。
- PC525 `os.sleep(100)` 位于上报后的模板循环尾部：存在节奏等待，但不是整个扫描只有 sleep。

非设备/非打印机模板中可见磁盘诊断、更新通知、地图更新、OneDrive 更新/报告、SilentCleanup、反馈任务、GatherNetworkInfo、RemoteAssistanceTask、WinSAT、SR 还原点任务、时区/时间同步、XblGameSaveTask、RecommendedTroubleshootingScanner、UWP 注册校验等。这里描述的是目标把它们纳入建议范围，未验证禁用的收益或副作用；含系统维护、还原点和游戏存档任务，不能视为统一的“无用任务”。设备、蓝牙、打印机相关模板本轮不展开。

slowly_sdjs_process 的 Process（Proto 0.0，原行 12–46）PC11 获取选择项，PC60 使用 `string.gmatch` 迭代分割结果；PC72 对迭代项调用 `E_EnablePlanTask(动态项,0)`。其模式按 `([^`、分隔字符串 `:@:`、`]+)` 拼接，实际是字符类排除规则，不能直接当作严格的多字符分隔符切割。

PC73 保存回调返回值 n，随后仅用于日志；PC73–102 没有比较/条件跳转检查 n，PC102 上报“优化成功/已优化”。已独立断言该区间没有比较、测试或 JMP opcode，且 PC72 C=2 保留一个返回值；区间内的迭代继续指令不是返回值检查。故“调用后成功提示”不等于计划任务已被禁用；宿主如抛异常仍可能中断流程，本结论只针对正常返回的错误码未作门槛。

## 4. 电源、虚拟内存和视觉效果：三个不同动作

| 动作 / Proto（原行） | 调用事实 | 成功/失败依据与边界 |
|---|---|---|
| HighPerformancePowerSolutions / 0.28（710–734） | PC17 请求 `powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c`；PC22 再 `/getactivescheme` | PC29/38 检查输出是否含“高性能”或“High Performance”，成功分支 PC53 上报，失败分支 PC69 通知失败；不是功耗/FPS测试，也不是按硬件挑选方案 |
| CheckingVirtualMemory / 0.29（736–760） | PC16 请求 WMIC computersystem 的 `AutomaticManagedPagefile=True`，计算机名使用 `%computername%` | PC23 查找“属性更新成功”，成功分支 PC36 上报并 PC50 请求重启，失败分支只记录日志；不是设置特定容量、迁移盘符或按内存倍数计算页面文件 |
| Tunedoptimalperformance / 0.32（805–844） | PC18 读取 HKCU Explorer\VisualEffects 的 VisualFXSetting；PC45 请求 reg add 将该 DWORD 设为 2 | PC52 匹配“操作成功完成”；失败分支 PC86 通知设置失败；已满足值的路径也可上报成功，尾部请求重启。不能由此宣称全部视觉选项已统一应用或真实性能已提升 |

这些判据依赖命令输出的语言/名称；不是稳定退出码加独立配置复核。所选 Lua 没有为缺少 WMIC 的系统显示兼容替代实现。本轮未查询当前机器是否支持或实际运行这些命令。已独立断言页面文件动作请求的确是 AutomaticManagedPagefile=True，而非容量设置。

“关闭自动磁盘优化”是另一条路径：slowly_fix_process Proto 0.27（原行 696–708）PC31 请求 SetValue，将 `HKLM\SOFTWARE\Microsoft\Dfrg\TaskSettings\fTaskEnabled` 设为字符串 `"0"`、类型码 4。C=1 丢弃返回值，PC38 随后上报成功；所选函数没有通过计划任务 API 关闭任务、重新读取该值或检查实际调度状态。因此不能把它等同当前全部系统版本的磁盘优化维护已可靠停用。

## 5. 桌面路径：有文件复制请求，但不是可靠的迁移事务

optimize_fix_check-2 的 Scan（Proto 0.2，原行 26–74）读取 User Shell Folders 和 Shell Folders 的 Desktop，并在 PC40 请求 `if exist <路径> (echo exist) else (echo null)`，PC46 搜索 exist 后分支上报。命令中的路径拼接未显式加引号，不能把含空格/命令元字符的路径处理当作已验证。

对应 optimize_fix_process-2 Process（Proto 0.3，原行 41–85）仅建一个 Desktop 配置项，目标为 `%USERPROFILE%\Desktop`；XP/Vista/Win7 分支直接返回。原路径和默认路径会展开环境变量、转小写、去掉末尾反斜杠。

关键控制流是：PC73 再请求原路径存在性检查，PC79 搜索 null，PC80/81 分支；只有命中该分支才到 PC89，先把 `HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders\Desktop` 写回默认值、类型码 2，再 PC111 调用 copyFolders(原路径,默认路径)。copyFolders（Proto 0.2，原行 24–38）PC9 请求 `xcopy "源" "目标" /E /I /Y`，C=1 丢弃执行结果。PC128 上报成功，PC132 请求重启。

由此只能确认“目录缺失判据下，先更新桌面路径，再请求覆盖式复制”；不能描述为可靠地把用户桌面迁移回系统盘。特别是源目录被判不存在时复制本来就可能失败，且没有成功验证、事务或本函数内的恢复步骤。也未见删除源目录，故不称为剪切移动。

## 6. 错误报告、同步、旧参数和服务动作

下面列参数是对调用点的摘要，不是可执行修复清单；类型码、注册表视图和宿主返回语义仍以 native 实现为未知。

| 函数 / Proto / 原行 | 明确调用 |
|---|---|
| closenonedrivesync / slowly 0.2 / 165–179 | PC30 SetValue：HKLM Policies\Microsoft\Windows\OneDrive，`disablefilesyncngsc=1`，类型4；不是 OneDrive 文件删除或云端数据清理 |
| aedebugauto / slowly 0.7 / 251–265 | PC30 SetValue：HKLM SOFTWARE\Microsoft\Windows NT\CurrentVersion\AeDebug，`auto=0`，类型1 |
| doreport / slowly 0.13 / 374–396 | PC36/48：HKLM SOFTWARE\Microsoft\PCHealth\ErrorReporting，`doreport=0` 和 `showui=0`，均类型4 |
| cpufenpeiziyuan / slowly 0.17 / 454–468 | PC30：HKLM SYSTEM\ControlSet001\Control\PriorityControl，字面值名 **win32prioritycontrol**，数值38、类型4；不能擅自改读成 Win32PrioritySeparation，也未证明该字面值名被系统用于调度 |
| iopagelocklimit / slowly 0.18 / 472–486 | PC30：ControlSet001\Control\Session Manager\Memory Management，`iopagelocklimit=134217728`，类型4 |
| autoreboot / slowly 0.16 / 436–450 | PC30：ControlSet001\Control\CrashControl，`autoreboot=0`，类型4 |
| shutdownautoclose / slowly 0.19 / 490–504 | PC30：HKCU Control Panel\Desktop，`autoendtasks=1`，类型1 |
| hungapptimeoutfun / slowly 0.20 / 508–522 | PC30：同桌面键，`hungapptimeout=3000`，类型1 |
| dooptoff / optimize 0.6 / 210–233 | PC37：HKEY_USERS\S-1-5-20 下 DeliveryOptimization\Settings，`DownloadMode=0`，类型4 |
| autodiskcheck / optimize 0.9 / 412–435 | PC37：HKLM SYSTEM\CurrentControlSet\Control\Session Manager，`AutoChkTimeOut=0`，类型4；不能由此推断所有开机磁盘检查已禁用 |
| disreport / optimize 0.10 / 438–473 | PC51 写 Policies\Microsoft\PCHealth\ErrorReporting 的 `DoReport=0`；PC63 写 Policies\Microsoft\Windows\Windows Error Reporting 的 `Disabled=1`，均类型4 |
| diswinsearch / optimize 0.11 / 476–501 | PC24 请求 E_StopService(WSearch)；PC40 写其 Services\WSearch\Start=4，类型4 |
| disprocomass / optimize 0.12 / 503–528 | PC24 请求 E_StopService(PcaSvc)；PC40 写其 Services\PcaSvc\Start=4；通知文字却仍为“禁用windows search”，与实际参数不一致 |

slowly 的上述常见 SetValue 动作保留返回值，再以是否等于0控制成功上报；这比完全丢弃结果多一层判断，但仍依赖尚未验证的宿主约定，不等于配置重新读取或性能验证。ControlSet001 也不是可以无条件替换成 CurrentControlSet 的名称。

本轮没有实测这些旧注册表值在当前 Windows 版本的支持程度、策略生效、资源占用或 FPS。名称“优化”“加速”不构成收益证据。

## 7. 安全相关名称不能直接算成动作

optimize_fix_process 把 Proto 0.5 注册为 safecenter（原行 207–208），但该函数只有 RETURN0，没有 CALL，独立断言通过。因此当前这个 Lua 名称不证明已关闭安全中心。不能把旧常量清单里的“安全中心”标签直接计入真实执行能力，也不能由此排除其它 native/载荷有相关功能。

其它明确但本轮不实施的行为包括服务停止/禁用请求、计划任务禁用请求。它们与 GameFixKit 的安全边界不同。本轮没有把目标脚本复制到项目，也没有更改 GameFixKit 的服务白名单、任务、安全设置或注册表写入范围。

## 8. 完成范围与未知

已回答：选定设置入口的实际调用点；计划任务不是单纯常量展示而有宿主禁用调用；该成功上报未检查返回码；电源/虚拟内存的具体动作与文本判据；桌面路径更新及复制顺序；若干旧调度/错误报告/同步参数的精确字面值；safecenter 是空 Lua 入口。

部分回答：宿主如何枚举和操作任务、解析注册表类型、实现命令执行和重启通知、失败/异常如何传播。其它系统优化与原生/受保护载荷仍在主调查中，不能据本报告宣称完整行为已知。

未验证：真实写入、系统副作用、运行时可达性/选择权限、变更生效、备份恢复的整体可靠性及性能收益。本轮仅文档分析，未运行真实修复，也未因目标自行显示“成功”而升级证据等级。
