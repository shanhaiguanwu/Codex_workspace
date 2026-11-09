# 指定接口 IPv4 DNS 自动获取与精确配置回滚（2026-11-09）

范围：只接受用户明确给定GUID的一个DHCP IPv4接口，将DNS恢复到DHCP来源；不批量更改、不按ping择优、不改IP租约、IPv6、设备驱动或服务。目标软件原规则的调用事实见[22号报告](22-network-static-analysis-2026-11-08.md)，本实现是有边界的独立安全设计，不照搬其覆盖式操作。

## 官方语义与命令范围

[Microsoft Set-DnsClientServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/set-dnsclientserveraddress?view=windowsserver2025-ps)区分静态地址列表与ResetServerAddresses恢复DHCP来源。InputObject接受CIM实例；[Get-DnsClientServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientserveraddress?view=windowsserver2025-ps)可按AddressFamily筛选。代码先唯一定位GUID和IPv4 CIM对象，再将这个对象交给Set命令；不以仅有InterfaceIndex的Set调用同时处理两族。没有使用Validate参数来主动探测远端DNS。

## 快照与准入

`snapshot(interface=GUID)`通过只读PowerShell系统查询及严格winreg读取，两次读取一致才返回JSON快照。包括：规范GUID、index、MAC、别名、DHCP标志、有效有序IPv4列表、IPv6 DNS列表、DNS注册开关和后缀、IPv4地址/前缀/来源，以及NameServer和DhcpNameServer原值及类型/缺失状态。NameServer的静态配置与有效列表必须一致；自动来源不能把当前DHCP地址保存成静态设置。

组策略NameServer、有效NRPT规则、非DHCP接口、非唯一实例、未知NameServer类型、非法/重复/非IPv4静态地址、MAC/index不确定等均拒绝。原值缺失与注册表读取被拒绝有不同处理，不用吞掉异常的通用读取函数猜缺失。仅支持常见六字节MAC、本地Windows DnsClient/NetTCPIP工具可用的场景。

summary展示原静态/自动来源、原静态地址顺序、DHCP当前提供地址及可能无可用DNS的风险。DHCP租约变化后的有效DNS不保证与快照时相同；恢复的是来源配置，不是冻结租约。

## 先备份、执行与复核

模块不建DB、不自行执行确认；父Executor必须先完成显式flag、不可被--yes绕过的二次确认以及`_record(kind="dns", before=完整快照)`，再调用apply。apply先核对接口身份、其余配置、NameServer及当前IPv4列表与原快照一致，避免误改另一接口或过期配置。

执行只将选中的IPv4 DNS CIM对象交给ResetServerAddresses。命令退出码非0即失败；成功返回后也必须重新读取，确认NameServer为自动来源、有效IPv4地址与当前DHCP提供地址一致，IPv6/注册设置/IP状态未变。无法读取或不一致都不应标记成功，保留备份供回滚。操作可能短暂断网，配置恢复不能撤销这段连接中断。

## 回滚和失败重试

回滚先验证快照与当前稳定身份及未触碰的配置；当前如果出现不同于原设置的新静态DNS，拒绝覆盖。原静态配置用受支持的系统API恢复**原顺序地址列表**；原自动配置用ResetServerAddresses恢复自动来源。之后才用严格winreg恢复原NameServer字符串表示、REG_SZ类型或缺失状态，此步仅用于恢复存储表示，绝不拿注册表写入冒充运行配置通知。

API和注册表回读两层均一致后才算恢复成功。API已恢复而原始存储格式写回被拒绝时，后续仍可用原备份重试；如果出现新的不属于本次的静态配置/接口身份变化则停止。多进程并发和系统变化没有跨API事务，无法证明时报告失败并保留记录，不能自动消除网络中断或声称联网可用性已验证。

## 验证

新增`tests/test_dns.py`共12项测试全通过：快照JSON及顺序/格式；快照不一致；静态→自动→原静态精确恢复；自动来源不被转换成静态租约；GUID/index/MAC/IPv6及外部静态变更拒绝；部分回滚失败后重试；命令/回读失败；dry-run零执行；恶意GUID/index/MAC/地址不能进入PowerShell；限定IPv4实例；权限错误不伪装缺失；静态IP/NRPT拒绝。

Python3.13命令：`python -m unittest discover -s tests -p test_dns.py -v`，12/12通过。PowerShell内置Parser只解析查询脚本文本，语法错误0；没有执行查询或修改命令。所有写入/故障由mock提供，没有真实改DNS、联网DNS探测或设备/打印机操作。完整项目回归和Executor集成结果由主任务记录。
