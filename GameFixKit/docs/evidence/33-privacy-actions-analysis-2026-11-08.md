# Cortana按钮与定位偏好调用点复核（2026-11-08）

只读分析当前安装样本，不执行目标、Lua VM、宿主回调或系统修复；不分析设备/打印机或安全软件操作。本文记录字节码控制事实、可接入范围及限制，不复制目标脚本正文。

## 1. 样本与方法

- 主程序：`A:\Program Files\RepairMaster\RepairMaster.exe`，35161616字节，SHA-256 `b6eabbde9168db50465cdd3d89db8ef85173bfb3bb40bf8b01dc41fc6e03ecf5`。
- 本轮重新调用REA `inspect_pe_resources`，Evidence `ev_af75e04d7af659f35f4bd09f89b4b398ff51de35177a7e0d2e3a3653815d396e`，资源覆盖complete。
- ZIPRES：偏移10335636，长度24116816，SHA-256 `8592829bcdd4af8ade0fd8fe66a41030fa51c58015af1caa2c3a53707776679a`。
- 复用历史`lua/luac_tool.mjs`中CLI main之前的ZIP/Lua纯数据解析定义，没有调用其CLI、目标VM或任何目标函数。Proto和PC均为零起始，行范围来自Lua调试信息。
- `scripts/optimize_fix/optimize_fix_process-4.data`内Lua SHA-256：`6de7d6c0876644f2e34f5f49ebb7c5251c04d97963e6f85528e9417ca18d5076`。
- `scripts/slowly_fix/slowly_fix_process.data`内Lua SHA-256：`ac5953bc2d69c8eaff3e4d09077802f417acb8dbc3bf093eb1d8665beb9774dd`。

上述两份Lua与既有`repairmaster-inventory-2026-11-03.json`逐字节摘要相同，独立断言通过。REA证明PE资源身份；下列指令/调用参数是分析者从该资源派生的事实，不是成功的native反编译或运行时观察。

本轮完整资源Evidence已通过REA原生导出到本地忽略目录`rea-ghidra-20261108-r2/privacy-resource-evidence.json`，13914字节、1条完整记录。没有为保存结果重复producer；原始数据不进入版本库。

## 2. Cortana标签实际修改任务栏按钮，不是AllowCortana策略

主Proto在PC24取得子Proto7闭包，PC25将其注册为全局`Cortana`。Process（Proto0.0，行11–63）从宿主取得勾选列表并遍历匹配项目；Cortana分支在PC76取得该函数，PC80调用它。因此不是只有一个未引用的常量名称；运行时列表内容及宿主选择权限仍未观察。

子Proto0.7原行216–241，共69条指令：

| PC | 调用/控制事实 |
|---|---|
| 8–9 | 将HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced和ShowCortanaButton放入局部Key/Value |
| 15–18 | 请求GetValue(Key,Value)，接收三个返回值；没有把“缺值”判为拒绝写入的门槛 |
| 32–37 | SetValue(Key,Value,0,4)，CALL B=5、C=2，接收一个返回值 |
| 38–41 | 保存iRet并与0比较，非零跳PC63；零分支继续成功上报 |
| 48 | E_UpAbnormalData成功消息 |
| 59–62 | E_NotifyCommonMsg(Reexplorer,重启桌面) |
| 63–68 | 按体系结构分支请求OpenWow并返回 |

精确候选是**HKCU现有ShowCortanaButton DWORD写0，隐藏旧版任务栏Cortana按钮**，不是现有只读观察的`HKLM\Software\Policies\Microsoft\Windows\Windows Search\AllowCortana`，也不是卸载或关闭整个助手。原项目观察值不能直接作为同一动作升级。

若项目接入，只实现已有DWORD的可回滚偏好，不自动发送重启Explorer请求，标题应明确“按钮”。这只能算目标动作中的注册表子步骤；用户可能需要手动重新登录/刷新桌面。没有证据表明Windows11当前版本提供此按钮或消费该旧值，缺值/错误类型应跳过，不能创建值或标为故障。

微软已说明Cortana的Windows独立应用于2023年退役，因此不应将这个旧按钮设置宣传为当前通用性能或隐私修复。参见[微软：Cortana支持结束](https://support.microsoft.com/en-us/cortana/end-of-support-for-cortana)；该文档不证明ShowCortanaButton在任意Windows版本的注册表契约。

## 3. ConsentStore定位动作的准确位置与结果分支

slowly主Proto在PC34取得子Proto12闭包，PC35注册为全局`ConsentStore`。Process（Proto0.0，行11–154）的对应分支在PC110取得该函数，PC114调用。

子Proto0.12原行356–370，共53条指令：

| PC | 调用/控制事实 |
|---|---|
| 8–9 | 全局path设为HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location；值名Value |
| 10–19 | 请求db_backup，CALL C=1，丢弃备份返回值 |
| 25–30 | SetValue(path,Value,"Deny",1)，CALL B=5、C=2，接收一个返回值 |
| 31–34 | 保存iRet，比较0；非零跳PC52返回 |
| 35–41 | 零返回值分支构造并发送修复成功上报 |
| 42–52 | 记录日志后返回；该函数未发出Explorer或系统重启通知 |

候选参数与现有`ConsentStore`只读观察路径/值名一致，但新增写动作必须以**已有REG_SZ、明确目标字符串Deny、原值和类型可恢复**为前提。它是HKLM机器范围，需要管理员；不能将其写成每应用或仅当前用户的细粒度权限。

定位可能供地图、自动时区和查找设备等功能使用，关闭权限会影响相关功能。微软说明位置权限与设备位置服务有不同层级，部分应用还能通过其它信号推测位置；因此不能承诺单改此内部注册表值就阻止所有定位。参见[微软：Windows定位服务与隐私](https://support.microsoft.com/en-us/windows/privacy/windows-location-service-and-privacy)。该公开说明没有为本次直接写ConsentStore的做法提供跨版本稳定性保证；注册表回读相等只能验证存储值，不能等同服务实际生效。

## 4. 接入建议与证据边界

两项可以作为单独选择的注册表偏好接入既有静态白名单，遵循已有值/类型检查、快照一致性检查、Executor._record持久备份、写后回读及精确类型回滚。读取不到或快照不一致就拒绝操作；不能照搬目标丢弃备份返回值、依赖宿主iRet==0就上报成功的行为。

本轮对两个写入CALL的opcode/B/C字段和选定常量参数作独立断言，均通过。没有实施目标修复、没有写HKLM/HKCU系统偏好，也没有重启Explorer。真正的OS适用性、宿主类型解释、策略覆盖与实际功能生效仍未验证；不将这两项计作完整目标行为等价。
