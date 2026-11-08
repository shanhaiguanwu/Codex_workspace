# 自动页面文件：回滚边界复核（2026-11-08）

## 结论

**本轮不足以安全接入自动页面文件写动作。** 不能只记录 `AutomaticManagedPagefile=False`，开启自动管理后再写回 False，就称为恢复原手动配置。当前可继续做只读诊断；要接入写入，需要完整的配置快照、恢复协议及受控验证。

未执行 RepairMaster、WMIC、CIM 写入、页面文件变更或重启，未更改应用代码。设备/打印机不在本调查范围。

## 已确认事实

目标 Lua 的 `CheckingVirtualMemory` 仅请求自动管理并通知重启，不是指定容量计算器。具体样本与 PC 已记录在[27号报告](27-settings-slowly-analysis-2026-11-08.md)。

Windows 将 `AutomaticManagedPagefile` 定义为可读写布尔值，True 表示系统管理页面文件；这不是包含手动盘符和容量的备份对象。[Win32_ComputerSystem](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-computersystem)

`Win32_PageFileSetting` 包含每个页面文件的路径、初始容量和最大容量；容量字段映射到 `Memory Management\PagingFiles`，配置修改可以延迟到启动才应用，创建实例还需要 `SeCreatePagefilePrivilege`。它与运行态不是同一个对象。[Win32_PageFileSetting](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-pagefilesetting)

运行态由 `Win32_PageFileUsage` 表达，其实际分配容量、当前/峰值用量不等同于下一次启动使用的配置。因此恢复配置后不能立即声称物理文件尺寸和当前运行态已恢复。[Win32_PageFileUsage](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-pagefileusage)

微软故障排查文档同时检查 `PagingFiles` 和 `ExistingPageFiles`，并指出自动管理时注册表可能不反映具体尺寸。该资料没有为任意写回 `ExistingPageFiles` 提供恢复契约；不能把该值当作可盲目还原的手动配置。[Windows freeze troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/windows-client/performance/windows-based-computer-freeze-troubleshooting)

## 当前实现为何还不够

项目目前只观察 `PagingFiles`。`core.registry_snapshot` / `registry_restore` 能保存并恢复某个原值的类型、内容和缺失状态，但没有为 WMI 管理模式、多个 PageFileSetting 实例及跨重启生效建立联合契约。现有 `rollback` 也没有页面文件专用操作类型。

以下情况不能被一个布尔快照或一条路径覆盖：

| 情况 | 必须明确的原状态/恢复问题 |
|---|---|
| 手动、多磁盘页面文件 | 每个 Name 对应的 InitialSize、MaximumSize，不能用单个系统盘默认值替代 |
| 已启用自动管理 | 应直接跳过，不能将自动模式下不完整的手动条目当成故障 |
| 原值缺失、空列表或读取失败 | 必须区分三者；未知读取不能作为缺失快照继续写入 |
| 自动模式造成实例集合变化 | 必须证明如何恢复原实例集合，不可只写回布尔或覆盖仍存在的条目 |
| 生效前/生效后回滚 | 配置恢复与启动后运行态恢复分别验收，不以立即回读布尔值代替 |
| 外部程序并发修改 | 备份前复核一致；回滚发现新配置时拒绝覆盖并提示，而非删除未知新条目 |

## 后续最小可接受方案

只读阶段可联合显示管理模式、全部已配置路径/容量和当前实际使用情况，并明确数据来源与“配置可能待启动生效”。读取未知应显示未知，不自动建议调大容量。

未来写动作应单独 plan，先校验管理模式、CIM实例集合及原始 PagingFiles 的一致性，持久记录完整 before，再改变模式，随后重新查询验证配置。必须有页面文件专用 rollback，恢复原模式和全部手动路径/容量，并在恢复失败时保留备份/失败状态。不得创建或删除物理 pagefile、改ACL或自动重启。

上述是实施门槛，不是已经验证的 Windows 恢复算法。还需在可重置的受控 Windows 环境验证：单盘、多盘、原配置为空、权限不足、变更中断、开启后尚未重启及开启后已重启。项目现行自动化禁止真实系统修复，本轮没有执行这些试验，因此不能将该功能计为“已接入且完整可回滚”。
