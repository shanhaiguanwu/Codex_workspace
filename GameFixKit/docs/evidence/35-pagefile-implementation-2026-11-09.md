# 自动页面文件：待启动配置事务（2026-11-09）

本轮依据[32号安全分析](32-pagefile-safety-analysis-2026-11-08.md)，把可回滚范围限定为**下一次启动采用的配置**，不是物理 `pagefile.sys` 内容、当前分配容量或内存运行态。未执行真实页面文件变更、物理文件操作或重启；设备/打印机排除。

## 公开依据与范围

- `Win32_ComputerSystem.AutomaticManagedPagefile` 是可读写布尔管理模式，并不包含原手动路径和容量。其 Name 用于避免把另一台机器的备份用于本机恢复。[Microsoft 文档](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-computersystem)
- `Win32_PageFileSetting` 提供 Name/InitialSize/MaximumSize，大小字段映射到 `Memory Management\PagingFiles`；这些配置可能等到启动才应用。[Microsoft 文档](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-pagefilesetting)
- `Win32_PageFileUsage` 是运行状态，不能以修改配置后立即读回其尺寸作为成功条件，也不把 usage 写回当作恢复。[Microsoft 文档](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-pagefileusage)

官方映射支持配置层恢复设计，但不保证所有 Windows/CIM provider 都立即反映注册表更新。因此实现必须独立回读全部配置；不一致只报失败、保留备份，不声称完成。

## 快照与前置条件

`gamefixkit/pagefile.py` 提供 `snapshot()`、`apply(before, *, dry_run=False, logger=None)` 和同参数的 `restore()`。数据库和确认流程由父 `Executor` 统一处理，必须在持久 `_record` 成功后才调用 apply；本模块不自行创建数据库。

快照包含版本、计算机身份、自动管理布尔值、所有规范化 CIM 配置实例、PagingFiles 原始值及类型或明确缺失状态，以及仅作信息展示的完整使用情况。计算机身份/配置读取两次一致才返回可用快照；运行使用量变化不判为配置变化。权限/读取失败不能冒充注册表值缺失。

写入仅支持能够在 CIM 与原 REG_MULTI_SZ 条目中互相核对的手动配置：最多32个本地绝对路径，每项明确初始/最大容量，容量必须为有效uint32、初始不大于最大，不接受UNC、相对路径、ADS、未知字符、重复路径或不一致实例。原值缺失与空列表保持区别。已自动管理无需再次改变。未知形态保留只读快照或拒绝写入。

## 应用、失败和恢复

1. apply 先验证 before，再重新读取当前完整配置。与 before 不同则拒绝修改。
2. 仅通过固定 PowerShell/CIM 请求把管理布尔值设为True，参数不包含目标数据拼接或目标脚本；命令退出失败立即报告失败。
3. 重新查询计算机、管理布尔、全部配置及原始注册表。只接受模式已True、实例/原值保留或明确的空/自动占位形态；不把任何输出成功文字当完成。
4. restore 若配置已与原快照一致则幂等返回；否则只允许本次可识别的自动配置形态。先关闭自动模式，再精确恢复 PagingFiles 原值/类型，或恢复原先缺失状态；不删除注册表键、不写 ExistingPageFiles、不创建/删除物理分页文件。
5. 恢复管理模式后注册表写入可能失败。重试允许模式已False但仍与本次自动配置匹配的中间形态；不必重新开启自动模式。最终必须再次比较计算机、布尔、完整实例集合和精确原值，任何不一致均保持失败，不应被父层标记为rolled_back。

状态归属采用完整配置的比较，不是系统级事务锁。外部程序若写出恰好相同的自动/中间形态，无法区分其事件来源；新的手动路径/容量或不同计算机明确拒绝覆盖。配置成功也不代表正在运行的分页文件立即改变，可能仍需用户手动重启。重启不会由本工具自动执行。

## 模拟验证

`D:\Dev\Path\Python\python.exe -m unittest discover -s tests -p test_pagefile.py -v`：**14/14通过**（0.011秒）。所有 CIM、注册表和命令接口均为mock；没有写HKLM、没有真实执行PowerShell变更。

覆盖：多磁盘配置精确往返、原值缺失与空状态、运行态不作为恢复目标、dry-run不查询/执行/写入、过期快照、畸形配置、模式写入失败和回读不一致、恢复中途失败后重试、外部手动配置冲突、回滚失败与幂等重试、路径/容量检查、缺失值和权限错误区别、CIM结果验证及另一台计算机拒绝恢复。

实际 Windows/provider 生效和跨重启运行态未验证；本轮只证明实现的配置协议与失败防护，不宣称真实效果已验收。

另执行一次真实只读 `pagefile.snapshot()`：rc=0，当前automatic=True、配置实例0个、usage实例1个、PagingFiles存在。没有调用apply/restore，没有输出机器身份或路径。此项证明本机只读CIM/注册表快照路径可用；当前已自动管理，应跳过写入，不拿它验证手动配置往返。
