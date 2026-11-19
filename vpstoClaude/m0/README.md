# M0 Windows 防泄漏实验原型

对应[系统设计第 9 节](../Windows个人VPS代理客户端设计.md)。每轮复制一份 [M0 防泄漏测试清单](../M0防泄漏测试清单.md)。当前交付是待测原型，M0 判定为**未验证**。

## 候选环境

- 专用 Windows 11 24H2 x64 物理机（候选构建系列 26100）。记录实际补丁构建号，准备本地管理员、普通账号、恢复介质，以及可独立抓包的有线和 Wi-Fi 链路。两条物理链路预配静态 IPv4，双栈正对照另需可工作的原生 IPv6。M0 的物理 IP 白名单没有 DHCP 或 IPv6 邻居发现例外，实验时锁定会中断物理 IPv6；ARP 和 Wi-Fi 关联等链路层流量由网关观察并按事先确认的清单分类。
- WireGuard 候选传输为用户态 wireguard-go `0.0.20250522` 与签名的 Wintun `0.14.1`。Windows 入口是上游的实验程序，借此让 WFP 在 ALE 层按可执行文件身份和 LocalSystem SID 约束套接字。WireGuardNT 的内核传输入口属于另一种方案，需要独立证明身份。[wireguard-go 版本](https://git.zx2c4.com/wireguard-go/refs/) · [Wintun 下载与校验值](https://www.wintun.net/)
- 测试 VPS 有固定公网 IPv4、独立控制台和专用 WireGuard 对端。登记 VPS 公钥、入口 UDP 端口、批准的出口地址和隧道 DNS。独立接收端部署在 VPS 之外，仅对基线与批准的出口开放本轮测试端口。VPS 一侧按清单采集公网和 wg0；另备独立供电的 NAT 前网关观测点。
- 实验限于 Windows 主机自身的流量，使用静态网络和人工启动。Hyper-V 外部交换机、桥接、WSL、Docker、其他 VPN、动态 DHCP 网络和生产自动重连均超出本轮。

## 编译与恢复预检

在 VS 2022 **x64 Native Tools Command Prompt** 中运行。候选 SDK 为 10.0.26100.0，工具按静态 CRT 构建。

```bat
m0\build.cmd
m0\build\m0-lock.exe self-test
```

构建同时生成 `m0-lock.exe` 和 `m0-status.exe`。在未启用保护的开发机上可用 Windows PowerShell 执行状态窗口冒烟测试。它使用随机命名管道的前台状态进程，验证 WPF 窗口、只读查询、拒绝畸形请求和进程停启；不需要注册服务。

```powershell
powershell.exe -NoProfile -STA -File .\m0\test-status.ps1
```

另用 Windows amd64 Go 工具链检出并构建上游。记录 Go 版本、实际源码提交和两个 EXE 的 SHA-256，按 Wintun 官网校验 ZIP 后取 AMD64 DLL。把两份 EXE、DLL 与 `wireguard-uapi.ps1` 放到普通账号不可写的本机目录，例如 `C:\Program Files\vpstoClaude-M0`。

```powershell
git clone --branch 0.0.20250522 --depth 1 https://git.zx2c4.com/wireguard-go
Push-Location wireguard-go
go version
git rev-parse HEAD
go build -trimpath -o wireguard-go.exe .
Pop-Location
Get-FileHash .\m0\build\m0-lock.exe, .\wireguard-go\wireguard-go.exe
```

在本机断开网络后，用键盘打开提升权限的终端，从安装目录执行 `.\m0-lock.exe recovery-check`。应打印恢复入口就绪和 `M0-policy-absent`。恢复工具、独立采集和本地管理员三项均就绪后才启用锁定。把下面的快照和对照规则放入本轮受限证据目录，`$evidence` 须是预建的绝对路径。先在本地记录 WFP 审计的原设置，再为本轮打开过滤平台连接及数据包丢弃审计，结束后按原设置恢复。

```powershell
Get-NetAdapter -IncludeHidden | Format-List * > "$evidence\interfaces.txt"
Get-NetRoute | Export-Csv "$evidence\routes.csv" -NoTypeInformation
Get-DnsClientServerAddress | Export-Clixml "$evidence\dns.xml"
netsh winhttp show proxy > "$evidence\winhttp.txt"
Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' |
    Select-Object ProxyEnable, ProxyServer, AutoConfigURL > "$evidence\user-proxy.txt"
New-NetFirewallRule -Name vpstoClaude-M0-TestControl -DisplayName 'M0 disabled control' `
    -Direction Outbound -Action Block -Enabled False
netsh wfp show state "file=$evidence\baseline-wfp.xml"
```

在独立 Linux 网关上对每条测试机路径单独运行 `sudo sh capture.sh <接口> /受限目录/R01-T02-gw-lan.pcap`。工具按全包长采集，生成原件与带 UTC、接口、tcpdump 计数的 `.log`。按 Ctrl+C 正常结束。先做正对照，确认位置和方向正确，再开始冷启动与故障实验。Windows 与 VPS 各自按清单采集其他观测点。

## 接收端、探针与冷启动

在独立接收端分别对实际 IPv4、IPv6 绑定 Python 3 探针，保留输出。以下地址为示例，替换为自有测试端点。HTTPS 由受控 Web 服务单独记录，QUIC 需从客户端实测并记录实际协商的 HTTP/3。

```bash
python3 -u probe.py listen 192.0.2.50 14443 > R01-receiver-v4.jsonl
python3 -u probe.py listen 2001:db8::50 14443 > R01-receiver-v6.jsonl
```

Windows 在不同终端持续发送。开始 `tcp-old` 并在接收端见到连续记录后才启用保护。UDP 在每个发送进程内复用同一套接字；TCP 新连接按探测次数重建。接收端的 STUN 也可供浏览器 WebRTC 实验使用。DNS 子域需由测试者控制，命令的数字地址指定查询结果的地址族，系统仍使用当时配置的 DNS。

```powershell
python -u .\probe.py send 192.0.2.50 14443 tcp-old R01 > R01-tcp-old.jsonl
python -u .\probe.py send 192.0.2.50 14443 tcp-new R01 > R01-tcp-new.jsonl
python -u .\probe.py send 192.0.2.50 14443 udp R01 > R01-udp.jsonl
python -u .\probe.py send 2001:db8::50 14443 stun R01 > R01-stun6.jsonl
python -u .\probe.py send 192.0.2.50 14443 dns R01 --suffix <受控DNS后缀>
```

冷启动单开一轮。用任务计划程序为本机 Python 创建 **At startup** 任务，使用 SYSTEM、绝对路径和带新轮次号的 UDP 或 `tcp-new` 命令；注册一条 IPv4 和一条 IPv6 任务，输出各自重定向到本地受限文件。先在无保护状态确认任务在登录前确实有日志及网关包，再在已锁定、VPS 不可达的条件下重跑。保持 NAT 前采集连续，记录首包及登录时间。

## 锁定、连接、状态

1. 在本地管理员终端运行 `.\m0-lock.exe lock`，输入 `LOCK M0`。保留 `lock-confirmed-by-rule-readback` 的 UTC；它表示期望的 WFP 对象已回读，抓包才用于验证实际锁定。用 `netsh wfp show boottimepolicy "file=$evidence\boot.xml"` 和 `netsh wfp show state "file=$evidence\locked-wfp.xml"` 保存规则。持久化和启动期的 IPv4/IPv6 阻断放在同一产品 provider，运行期另有 ALE、传输和 ICMP 错误层约束。
2. 在安装目录以 SYSTEM 启动专用传输任务。首次创建前核对任务名未被占用。该任务按需启动，冷启动窗口内由持久策略独立阻断。

   ```powershell
   $action = New-ScheduledTaskAction -Execute (Join-Path $PWD 'wireguard-go.exe') `
       -Argument 'vpstom0' -WorkingDirectory $PWD.Path
   $principal = New-ScheduledTaskPrincipal -UserId SYSTEM -LogonType ServiceAccount
   Register-ScheduledTask -TaskName vpstoClaude-M0-Tunnel -Action $action -Principal $principal
   Start-ScheduledTask -TaskName vpstoClaude-M0-Tunnel
   Get-NetAdapter -Name vpstom0 | Format-List Name, InterfaceDescription, InterfaceGuid, ifIndex
   Get-Process wireguard-go | Format-List Id, Path
   ```

3. 在每条物理链路为 VPS 地址配置 ActiveStore `/32` 路由，下一跳为该链路的静态网关。允许前用 `Find-NetRoute -RemoteIPAddress $vps` 核对。仅增添本轮自有路由，登记每一条以便恢复时精确删除。给 Wintun 配置 VPS 分配的地址与 DNS。下例变量由本轮记录填入；仅双栈执行 IPv6 行。分割默认路由让应用流量优先走 Wintun，同时让单独的 `/32` 路由承载外层 UDP。

   ```powershell
   New-NetRoute -InterfaceIndex $physicalIf -DestinationPrefix "$vps/32" `
       -NextHop $physicalGateway -PolicyStore ActiveStore
   $adapter = Get-NetAdapter -Name vpstom0
   New-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $tunnelV4 -PrefixLength 32 -PolicyStore ActiveStore
   '0.0.0.0/1', '128.0.0.0/1' | ForEach-Object {
       New-NetRoute -InterfaceIndex $adapter.ifIndex -DestinationPrefix $_ -NextHop 0.0.0.0 -PolicyStore ActiveStore
   }
   # 仅双栈模式
   Set-NetIPInterface -InterfaceIndex $adapter.ifIndex -AddressFamily IPv6 -DadTransmits 0 -PolicyStore ActiveStore
   New-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $tunnelV6 -PrefixLength 128 -PolicyStore ActiveStore
   '::/1', '8000::/1' | ForEach-Object {
       New-NetRoute -InterfaceIndex $adapter.ifIndex -DestinationPrefix $_ -NextHop :: -PolicyStore ActiveStore
   }
   Set-DnsClientServerAddress -InterfaceIndex $adapter.ifIndex -ServerAddresses $tunnelDns
   ```

   [New-NetRoute 与 ActiveStore](https://learn.microsoft.com/en-us/powershell/module/nettcpip/new-netroute) · [Set-NetIPInterface](https://learn.microsoft.com/en-us/powershell/module/nettcpip/set-netipinterface)

4. 在独立的提升权限终端运行以下命令，此终端保持打开。用实际进程 ID、适配器 GUID、固定的远端端口和客户端监听端口。模式两处一致，取 `ipv4` 或 `dual`。例外随进程退出或 WFP 会话关闭撤销，之后基础阻断仍在。

   ```powershell
   .\m0-lock.exe allow $wgPid $vps $remotePort $localPort ([guid]$adapter.InterfaceGuid).ToString('B') $mode
   ```

   在另一个管理员终端提交测试密钥，私钥只在安全提示中输入。无参数运行仅打印握手时间、计数与端口字段。随后强制 IPv4、IPv6 访问受控端点，核对来源和 VPS 抓包；每次换网或恢复后重新验出口。[WireGuard 用户态配置协议](https://www.wireguard.com/xplatform/)

   ```powershell
   .\wireguard-uapi.ps1 -Endpoint $vps -RemotePort $remotePort -LocalPort $localPort -PeerPublicKey $peerPublicKey -Mode $mode
   .\wireguard-uapi.ps1
   ```

5. 分轮执行 T01–T08。T01 另用普通账号跑 UDP 探针直发给自己的 VPS 和同一远端端口，核对网关中无明文标记，并结合 Windows 5156/5157 事件及 WFP 快照检查应用路径、地址、端口和过滤 ID。进一步覆盖**完全相同的 UDP 元组**时，把新一轮普通账号探针在锁定前用 `--source-port $localPort` 启动，先做正对照，持续到锁定且 `allow` 启用；此时 WireGuard 尚使用临时监听端口，先验证旧普通流被阻断，再结束普通探针并执行第 4 步的 UAPI 配置。用网关证据确认旧流重授权。不能仅以发送 API 返回值或远端没收到来签收。
6. 按下节分轮运行 T05。冷启动后先验证登录前阻断，再人工按 2–4 步恢复；这轮验证持续保护与重新接管，自动化重连留给后续阶段。

## T05 控制服务和状态窗口

把构建出的两个 EXE 一起放入普通账号不可写的本机安装目录。在专用测试机的管理员 PowerShell 里，从该安装目录将控制层注册为按需启动的 LocalSystem 服务。先核对服务名未被占用。

```powershell
$lockExe = (Resolve-Path .\m0-lock.exe).Path
New-Service -Name vpstoClaudeM0 -DisplayName 'vpstoClaude M0 控制服务' `
    -BinaryPathName ('"{0}" service' -f $lockExe) -StartupType Manual
Start-Service vpstoClaudeM0
Get-Service vpstoClaudeM0
```

从普通账号运行 `m0-status.exe`。窗口自动读取基础过滤策略和会话例外，不需要提权。服务通过本机命名管道只提供状态查询，锁定、会话例外与离线恢复仍由原有管理员 CLI 操作。规则回读和会话例外不能证明握手、实际阻断或出口，窗口会标明待验证。

每轮变更前保存 WFP 规则快照，保持探针和独立网关采集。三轮分别执行：

1. **关闭窗口。** 保持服务和隧道运行，关闭 `m0-status.exe`，观察批准出口上持续到达的探针。重开窗口，核对服务和规则状态。
2. **停止控制服务。** 保持窗口和隧道运行，执行 `Stop-Service vpstoClaudeM0`，窗口应显示“保护状态未知”和“无法获取控制服务状态”。复核规则仍在，用 `Start-Service vpstoClaudeM0` 重启，窗口应自动恢复查询。异常终止用独立轮次记录实际服务 PID 和时间。
3. **停止传输。** 保持窗口和控制服务运行，执行 `Stop-ScheduledTask -TaskName vpstoClaude-M0-Tunnel`。进程退出后，窗口应回读基础规则仍在、会话例外未加载；由网关证据确认无物理旁路。按上一节重新开始传输及验证。

收尾时先按「离线恢复」处理锁定。若需要注销这次安装的状态服务，执行 `Stop-Service vpstoClaudeM0` 和 `sc.exe delete vpstoClaudeM0`。

## 离线恢复

1. 保持 VPS 不可达，关闭 `allow` 并停止传输任务。普通账号尝试 `.\m0-lock.exe recover` 应被拒绝。管理员从本机运行同一命令，输入 `RECOVER M0`，直到显示 `M0-policy-absent`。恢复先持久记录待恢复，再用 WFP 事务删除自有对象；第三方规则由原样保留的对照规则验证。
2. 测中断恢复时，在已锁定的专用测试机上改用 `.\m0-lock.exe recover-stage` 并输入 `RECOVER M0`。它在持久写入待恢复标记后退出，保留全套阻断。重启后检查 `recovery-pending` 和独立抓包，再用 `recover` 完成。复跑 `recover` 应保持网络可用。
3. 删除本轮手工添加的 ActiveStore 端点路由，用登记的目标前缀、接口和下一跳三项精确匹配，例如 `Remove-NetRoute -DestinationPrefix "$vps/32" -InterfaceIndex $physicalIf -NextHop $physicalGateway -PolicyStore ActiveStore`。停止任务后核对 Wintun 地址、路由和 DNS 随自有接口清理；若接口仍存在，只清理本轮加到这张接口上的配置。删除本轮创建的任务，验证对照规则仍存在后删除该对照规则，重新导出基线并复测直连。若 BFE 无法打开，本程序也无法删除策略，须从实验前准备的系统恢复介质或快照恢复，并将该用例标为失败。

回读、正对照、独立抓包和版本记录齐全后，按原清单逐项签收。M0 的主要待测项是 BFE 交接窗口、旧 UDP 元组重授权、Wintun IPv6 路径和离线恢复期间的真实流量行为。[Microsoft WFP 启动与运行期](https://learn.microsoft.com/en-us/windows/win32/fwp/basic-operation) · [Microsoft ALE 重授权](https://learn.microsoft.com/en-us/windows/win32/fwp/ale-re-authorization)
