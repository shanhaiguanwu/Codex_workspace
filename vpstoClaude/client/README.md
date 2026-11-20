# vpstoClaude Windows 客户端候选版

实现 [系统设计](../Windows个人VPS代理客户端设计.md) 的客户端链路。沿用 M0 的用户态 wireguard-go 与 Wintun，物理出口例外受套接字归属程序及 LocalSystem 限制。当前仅供隔离实验，物理机尚未签收。

## 构建与模拟验证

在 VS 2022 x64 Native Tools Command Prompt 中运行：

```bat
client\build.cmd
client\test.cmd
```

产物在 `client/build`。其中 `vpstoClaude.exe` 是 WPF 客户端，`vps-service.exe` 是控制服务，`m0-lock.exe` 负责 WFP 与本地离线恢复。窗口启动时只查询本机状态管道。没有服务时显示状态未知，并禁用操作。模拟测试不调用 Windows 网络管理入口。

点击 **VPS 连接配置** 可填写并校验 WireGuard 对端、隧道地址、DNS 和出口探针。直接运行构建产物可试填和做格式校验。

## 专用测试机部署

1. 准备 Windows 11 24H2 x64、.NET Framework 4.8 或更新版本、可观测的有线和 Wi-Fi 静态 IPv4 链路、本地管理员和恢复介质。当前候选面向宿主机和专用 Wintun。DHCP、桥接虚拟机、WSL、Docker 和第三方 VPN 需另外验证。M0 状态服务与本服务共用 WFP 策略归属，验收时只运行当前版本。导出诊断需要 Node.js 22+。
2. 参照 [M0 构建说明](../m0/README.md) 准备 x64 的 wireguard-go `0.0.20250522` 和 Wintun `0.14.1`。记录源码提交和编译器，核对上游签名和二进制哈希，再按下列命令装配候选包。版本号已存在时，复用该版本原产物。在测试机执行安装脚本前，通过独立渠道核对 ZIP、manifest 和脚本的 SHA-256。当前代码未签名。

   ```powershell
   .\client\pack.ps1 -Version 0.1.1 -WireGuard $wgExe -WireGuardSha256 $wgHash -Wintun $dll -WintunSha256 $dllHash -Notices $licensesDir -BuildInfo $buildInfo
   ```

3. 在专用测试机上，从已安装的客户端打开 **VPS 连接配置** 并授权管理员窗口。停止控制服务并确认保护已解除后，再保存配置。填写经独立渠道核对的 VPS 公钥、固定入口、批准出口、隧道地址、隧道 DNS 和探针 URL。仅 IPv4 可将 IPv6 三项留空。独立接收端的 HTTPS 探针应返回单个纯文本公网 IP。首次保存需在独立的掩码输入框录入 Windows 端 WireGuard 私钥。已配置时留空可保留私钥，磁盘只保存受访问控制保护的 DPAPI 密文。也可使用 [配置模板](./profile.example.json) 和下列命令行导入方式。

   ```powershell
   .\deploy.ps1 -Action install -Version 0.1.1 -ManifestSha256 $manifestHash
   $installed = Join-Path $env:ProgramFiles 'vpstoClaude\0.1.1'
   .\deploy.ps1 -Action profile -InstalledDirectory $installed -Profile $profileJson
   Start-Service vpstoClaudeClient
   ```

4. 从普通账号打开 `vpstoClaude.exe`。先做无保护正对照，再启用保护，确认基础规则回读之后连接。桌面操作经本地管理员授权。连接核对规则、对端握手、路由、DNS 和批准出口。普通断开撤销会话例外，保留持久阻断。网络变化、唤醒和周期验证会使之前的出口结果失效或更新。
5. 在未启用保护时可导出 `normal`，出口验证通过后可导出 `proxied`。复用 MyIP 的 `myip.claude.v1` 探针，网页手动导入。桌面导出不触发付费流式请求，采样期间状态变化会中止保存。VPS 和独立流式样本使用原有探针及显式参数。

## 离线恢复和维护

在线解除先确认直连后果，再授权。服务不可用时，从测试机本地控制台停服务，运行版本目录中的恢复脚本。它会先保存离线恢复标记，再调用原型的规则清理工具。进程中断后保留待恢复状态。

```powershell
Stop-Service vpstoClaudeClient
& (Join-Path $installed 'deploy.ps1') -Action recover -InstalledDirectory $installed
```

升级和回滚只允许在服务停止且确认 WFP 基础策略不存在时进行。使用新包脚本的 `-Action upgrade`，提供旧版本目录、新版本和 manifest 哈希。回滚用 `-Action rollback`，提供当前目录、旧版本和旧 manifest 哈希。安装目录按版本保留。卸载用 `-Action uninstall`，先完成授权恢复。注销服务后保留版本文件和受限配置，供复核和回滚。

## VPS 和独立接收端

1. 使用可通过供应商控制台管理的 Linux VPS，按发行版安装 WireGuard。用各自的测试私钥，通过独立渠道登记公钥。可将以下内容作为 `/etc/wireguard/wg-vps.conf` 的起点，按实际网络规划替换地址和密钥。[WireGuard 官方快速入门](https://www.wireguard.com/quickstart/)

   ```ini
   [Interface]
   Address = 10.66.0.1/24
   ListenPort = 51820
   PrivateKey = <VPS private key>

   [Peer]
   PublicKey = <Windows client public key>
   AllowedIPs = 10.66.0.2/32
   ```

2. 在供应商边界与 VPS 防火墙打开隧道 UDP 端口。开启 IPv4 转发，为试验子网配置公网源地址转换，并把 DNS 监听与访问限制在隧道接口和授权子网。用 `wg-quick up wg-vps` 启动，并用 `wg show wg-vps` 检查。双栈轮次使用供应商可路由的真实 IPv6 前缀、打开 IPv6 转发并配置返回路由，给 peer 增加其 IPv6 /128。仅 IPv4 轮次移除 IPv6 配置。
3. 在隧道 VPS 之外部署接收端，分别提供 IPv4 和 IPv6 HTTPS URL，返回该连接的实际公网源地址。先用 VPS 和常态 Windows 各做一次正对照。独立网关、Windows、VPS 的抓包以及 TCP、UDP、STUN、DNS、HTTP/3 验收按 [M0 清单](../M0防泄漏测试清单.md) 执行。

候选 ZIP 自带安装说明、示例配置、依赖来源及许可证，校验清单另附。真实 SCM、WFP、路由、传输、升级、回滚与防泄漏抓包仍待目标环境验收。以上部署和运维命令只在专用测试环境执行。
