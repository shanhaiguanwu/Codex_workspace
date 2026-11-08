# RepairMaster 网络功能调用点复核（2026-11-08）

本轮只读分析当前安装文件，不启动 RepairMaster、不运行 Lua/命令、不改网络配置、不发起测速或 DNS 请求。没有将目标脚本正文、密钥或私有接口实现复制到项目。此文是功能分析，不是 GameFixKit 新功能或真实修复验收。

## 样本与证据层次

- 当前文件：`A:\Program Files\RepairMaster\RepairMaster.exe`，34,466,832 字节，SHA-256 `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`。
- 本轮 REA `inspect_pe_resources` Evidence：`ev_0e86d7851d34985b6b4f0c3665c7b7c69d734f8d939aec736ddfb7d3fd76ea30`，资源检查覆盖 complete。与先前保存的 [15 号证据](15-rea-round2-2026-11-04.json) 身份一致。
- `ZIPRES/IDR_ZIPRES`：文件偏移 10,316,180，长度 23,442,328，SHA-256 `7bf2ebd17621c8632ffa1a38a5fc09e79482bd5c390ee5856d9e8eb8943110c0`。
- 由该资源在内存读取 `scripts/network_fix/*.data` 内嵌 Lua；当前 8 个网络 Lua 与历史 `A:\A_workspace\REA-RepairMaster\lua\out\network_fix` 的输入逐字节相等，8/8 assert 通过。
- 复用历史纯字节解析器 `lua/luac_tool.mjs`，只加载其 main 之前的 ZIP/Lua 数据解析定义，不执行工具 CLI、目标 VM 或宿主回调。解析器 SHA-256：`f3476e4e77272e5d5d1cc3fec9806b0c3a1a74b439eae191da38a4e5b6b7778b`。
- 以下 Lua 调用点、常量参数和跳转关系是 analyst-derived 静态事实，不是 REA native 反编译结果或运行观察。Proto 编号按解析树从 0 开始，PC 为函数内零起始指令序号，行号为字节码调试元数据。

| 当前内层 Lua | SHA-256 |
|---|---|
| `fixdhcp_check` | `6b4dea3ea1abbdf22e8b22247bdad1f7218435086162d67d12aa63be6a6620b0` |
| `fixdhcp_process` | `ebcdbc3eb740901bee4087ab27aceb18918af6fd57bb436de3c810fc16575bfb` |
| `networkfind_check` | `d6f3c5da8994fb3976a15177fa529ca8d10f7922fea646fdc8da378ef58027dd` |
| `networkfind_process` | `e48dc9d4ec876890cf803610dda7fc860ebc11fa90b026ff609455033af1311d` |
| `resetwinsock_process` | `1071d71f3e6307c2943ac82eb5c4849a7293ca3e52f1dbdd5abb11a634afcb28` |

## 1. “开启网络发现”：扫描上报存在，所选修复入口只返回零

`networkfind_check` 的 Scan（Proto 0.0，原行 11–15）PC2 调用 `E_UpAbnormalData`，上报名称“开启网络发现”、`fixitem=netfind`、`choice=3`。这个函数没有先查询服务、防火墙或网络发现状态；因此该条目本身不能解释为“检测到网络发现已关闭”。

`networkfind_process` 将 Proto 0.0 注册为 `Process`。该 Proto 原行 11–13 恰好三条指令：LOADI 将 r0 设为 0，RETURN1 返回 r0，末尾 RETURN0。已用 assert 核对 opcode 序列 `[1,72,71]` 和返回常量 0；没有 CALL、写操作或通知。

同文件另有 `clearcon` 和 `readFileadd` 辅助闭包，分别含 `io.open(...,"w")`、写空字符串，以及读文件逻辑，但 Process 不调用它们。本次已将过去“网络发现脚本文件写入路径未知”的缺口缩小为：**当前选定 Lua 修复入口不执行这些文件操作，也没有实现网络发现开关动作**。尚不能排除宿主在 Lua 之外另有处理，亦不能将返回零直接解释为宿主定义的成功。

## 2. DHCP：固定中文接口名 + 中文命令输出，不是通用适配器发现

`fixdhcp_check` Scan（Proto 0.0，原行 12–75）：

- PC4 读取其自身 HKCU 标记 `fixdhcp`，后续受标记判断控制；不能假定每次扫描都重做检查。
- PC32 请求 `E_SyscmdShellExcute("netsh interface ipv4 show config")`。
- Windows 7 分支 PC49/53 对“本地连接”“无线网络连接”调用 `getDHCPStatus`；Windows 10/11 分支 PC88/92 使用“以太网”“WLAN”。该辅助函数按中文“接口”“的配置”“DHCP 已启用”模式取状态，调用方查找“否”。
- 当任一所选接口被判断需要修复时，PC125 请求 `nslookup www.baidu.com`；PC135 查找“找不到”，匹配分支 PC140 才上报“网络中IPV4使用固定IP，不可上网”。因此它不是“存在静态 IP 就一定报错”，也不是完整连通性测试。

`fixdhcp_process` Process（Proto 0.0，原行 11–100）重新查询配置，仍使用上述四个固定接口名。满足对应“否”判断后，每个接口依次请求两条命令：`netsh interface ip set address name="接口名" source=dhcp` 和 `netsh interface ip set dns name="接口名" source=dhcp`，由 `cmd /c ` 前缀交给 `os.execute`。

| 分支 / 接口 | `os.execute` PC（地址、DNS） |
|---|---|
| Win7 / 本地连接 | 74、82 |
| Win7 / 无线网络连接 | 101、109 |
| Win10/11 / 以太网 | 143、151 |
| Win10/11 / WLAN | 170、178 |

后续 PC187 上报成功，PC189 写自身时间标记，PC193 请求 `E_NotifyCommonMsg("Restart","重启")`。上述命令 CALL 的 C=1，丢弃返回值；脚本未在这些调用后核验命令退出结果。因此只能证明“提出命令并上报”，不能将上报成功当作配置已生效的证据。自定义接口名、非中文输出和宿主返回语义仍有限制。

## 3. DNS“择优”：测 ICMP 延时，再更改接口 DNS

`resetwinsock_process` 中 FixdnsProcess（Proto 0.4，原行 73–121）：

1. PC14–19 构建五个候选：`119.29.29.29`、`223.5.5.5`、`114.114.114.114`、`180.76.76.76`、`101.226.4.6`。
2. PC29 对每个候选调用 `ping`；PC30–36 判断非假值且小于当前最小值，再保存候选和延时。不是直接使用常量列表的第一项。
3. 找到候选时 PC52 调用 `FixDNS(候选)`；找不到时 PC64 调用 `FixDNS("114.114.114.114")`。
4. PC73 调用 `os.execute("ipconfig /flushdns")`，PC84 上报成功，PC88 请求重启。这里也没有在上报前验证系统命令退出结果。

`ping`（Proto 0.5，原行 123–137）拼接 `ping -n 1 -w 1 <候选地址>`，PC9 走宿主命令执行，另有 PC16 `io.popen` 分支；PC26 使用中文模式 `时间=(%d+%.?%d*)` 查找耗时，PC29 将捕获值交给 `tonumber`。因此这是单次 ICMP ping 输出的比较，**不是 DNS 查询耗时、解析正确性、丢包率或可用性测量**。非中文输出，以及“时间<1ms”等不匹配该等号模式的形式，不能由此取得数字；没有候选数字时会走固定 DNS 回退。

## 4. 设置 DNS 的范围比“择优一个地址”更广

`FixDNS`（Proto 0.6，原行 139–176）实际调用点：

- PC17 对 `HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces` 调用 `EnumSubKey`，之后循环各子键；本函数没有先筛选“活动接口”或当前默认路由。
- PC37 检查子键 `NameServer` 是否存在，PC45 读取；非 nil 分支 PC57 调用 `SetValue(该接口键,"NameServer","",1)`。这会请求清空已有静态 DNS 字符串，不是只修改新选地址。
- PC61 调用 `KeyGetValue(Control\Network 路径, 接口子键)` 取得名称；PC64 对返回值与 0 比较，非零分支继续。宿主如何将 GUID 映射成连接名仍须 native 证据。
- PC78 调用 `os.execute`，参数由 `netsh interface ip set dns name=`、连接名、` static `、选中 DNS 拼接。
- PC96 再调用 `os.execute`，参数拼接 `netsh interface ip add dns name=`、连接名、` 8.8.8.8 index=2`。所以选中地址为主 DNS，另添加固定 Google DNS 作为第二项。

这些 CALL 都是请求事实。宿主 `SetValue` 的类型转换、注册表视图、权限失败路径，以及 netsh 对无引号接口名的实际处理未观察。所选 Lua 中未见在更改这些接口值前读取并持久保存旧配置、或在失败时恢复的配套调用；不能据此断言整个宿主完全没有外层备份。

## 5. Winsock 与代理的证据边界

ResetwinsockProcess（`resetwinsock_process` Proto 0.3，原行 55–71）请求 `os.execute("netsh winsock reset")`，随后上报成功并通知重启。所选函数没有 `netsh int ip reset`；不能把 GameFixKit 的复合网络栈计划当成目标此函数的逐步等价实现。

主分析代理另只读检查当前安装目录已有 `log/RepairMaster.log`，观察到两次 `resetproxy_check.lua:26` 的 `attempt to call a nil value (global 'E_InternetConnectForProxy')`。这是历史运行日志观察，并非本轮启动或受控重放：可说明这些记录中的代理检测在该调用处失败，不能推出所有版本必然失败、当前永远未注册该函数，或所有代理修复入口都不可用。原始日志身份、偏移和日期由本轮主报告记录；本节不是独立重采集的 REA Evidence。

## 结论与剩余问题

已回答：网络发现当前 Lua Process 无实际动作；DHCP 的目标接口、语言依赖和命令调用点；DNS 候选选择方法、失败回退、所有接口遍历和固定第二 DNS；命令返回值没有支撑“成功”上报。

部分回答：宿主通知是否真正重启、SetValue/KeyGetValue 的实现与参数解释、权限失败和外层备份、代理回调为何在历史运行中缺失。

未验证：实际系统改动、断网风险下的撤销、策略/配置生效、外网 DNS 真实表现、native 层是否另有网络发现实现。只增加分析文档，没有修改应用代码；未运行系统修复或新增真实网络测试，也不把静态结果升级为性能或安全收益证明。
