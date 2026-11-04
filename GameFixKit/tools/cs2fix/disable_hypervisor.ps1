# 关闭 Hyper-V hypervisor 启动（可逆）并留档。需以管理员运行。
# 用法: powershell -ExecutionPolicy Bypass -File disable_hypervisor.ps1
$ErrorActionPreference = 'Continue'
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = Join-Path $out 'disable-hypervisor.log'
Start-Transcript -Path $log -Force | Out-Null

Write-Output "== 1) 修改前 bcdedit =="
bcdedit /enum "{current}" 2>&1 | Out-String

Write-Output "== 2) 关闭 hypervisorlaunchtype =="
bcdedit /set hypervisorlaunchtype off 2>&1

# 部分新版本有 vsmlaunchtype（VBS/VSM 专用），若存在也关闭，否则忽略
$enum = bcdedit /enum "{current}" 2>&1 | Out-String
if ($enum -match 'vsmlaunchtype') {
    Write-Output "== 3) 检测到 vsmlaunchtype，设为 off =="
    bcdedit /set vsmlaunchtype off 2>&1
} else {
    Write-Output "== 3) 本机无 vsmlaunchtype 项，跳过 =="
}

Write-Output "== 4) 修改后 bcdedit =="
bcdedit /enum "{current}" 2>&1 | Out-String

Write-Output "== 5) 当前虚拟化状态（重启前，预期 HypervisorPresent 仍为 True） =="
Get-CimInstance Win32_ComputerSystem | Select-Object HypervisorPresent | Format-List | Out-String
Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue |
    Select-Object VirtualizationBasedSecurityStatus | Format-List | Out-String

Stop-Transcript | Out-Null
Write-Output "DONE $log"
