# vpstoClaude Windows x64 实验安装包

仅在专用测试机上执行。准备 Windows 11 24H2 x64、.NET Framework 4.8 或更新版本、本地管理员、恢复介质、测试 VPS 和独立抓包网关。首次安装和密钥登记不启用锁网。正式防泄漏验收前，请先完成正对照和离线恢复预检。

## 校验并安装

将 ZIP 和从可信渠道获取的校验文件分别带到测试机。解压前用 `Get-FileHash` 核对 ZIP 的 SHA-256。解压到新目录后，用校验文件核对 `SHA256SUMS.json`，再用该清单核对 `deploy.ps1`。包内应用和部署脚本是未签名的实验候选。Wintun DLL 保留上游签名。安装器还会复核核心文件的哈希。

在测试机的本地管理员 Windows PowerShell 中进入解压目录。设置以下变量，使用校验文件中的实际 manifest SHA-256 和包版本。若 Windows 阻止本地脚本，在核对哈希后仅解除这份 `deploy.ps1` 的下载标记。

```powershell
$version = '0.1.1'
$manifestHash = '<校验文件中的 SHA256SUMS.json 哈希>'
Get-FileHash -LiteralPath .\SHA256SUMS.json, .\deploy.ps1
.\deploy.ps1 -Action install -Version $version -ManifestSha256 $manifestHash
$installed = Join-Path $env:ProgramFiles "vpstoClaude\$version"
```

从安装目录启动 `vpstoClaude.exe`，点击 **VPS 连接配置** 并授权管理员窗口。控制服务停止且保护已解除时可以保存。首次保存需在单独的掩码框录入 Windows 端 WireGuard 私钥。双栈需要填写 IPv6 隧道地址、独立 HTTPS 探针及获准的 IPv6 出口。探针返回单个纯文本源地址。

也可复制 `profile.example.json`，填入真实测试参数后通过命令行导入。命令行会单独提示输入私钥。

```powershell
.\deploy.ps1 -Action profile -InstalledDirectory $installed -Profile .\profile.json
```

通过窗口保存或命令行导入后，执行离线恢复预检并启动控制服务。

```powershell
& (Join-Path $installed 'm0-lock.exe') recovery-check
Start-Service vpstoClaudeClient
```

从普通账号启动安装目录内的 `vpstoClaude.exe`。开始锁定实验前，确认独立网关正在采集、未锁定正对照已保存、本地管理员可以离线操作。MyIP 诊断导出需另外准备 Node.js 22+。

## 离线恢复

用本地管理员停止服务，运行安装目录中的恢复脚本，并按提示确认。该操作会恢复常态直连。使用备好的恢复介质应对无法通过 BFE 清理的故障。

```powershell
Stop-Service vpstoClaudeClient
& (Join-Path $installed 'deploy.ps1') -Action recover -InstalledDirectory $installed
```

恢复基线后可用 `-Action uninstall` 注销服务。源码版本、编译器和依赖校验信息在 `BUILD-INFO.json`，许可证在 `licenses/`。
