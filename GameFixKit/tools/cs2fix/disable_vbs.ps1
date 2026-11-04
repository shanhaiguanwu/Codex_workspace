# 关闭 VBS（Virtualization Based Security）主开关——让 hypervisor 不再被强制启动。
# 需管理员运行。会先备份原值到文件，可用 restore_hypervisor.ps1 回滚。
$ErrorActionPreference = 'Continue'
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = Join-Path $out 'disable-vbs.log'
Start-Transcript -Path $log -Force | Out-Null

$dg = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard'
$hello = "$dg\Scenarios\WindowsHello"

Write-Output "== 1) 修改前状态 =="
Get-ItemProperty $dg -ErrorAction SilentlyContinue | Select-Object EnableVirtualizationBasedSecurity,WasEnabledBy,Locked | Format-List | Out-String
Get-ItemProperty $hello -ErrorAction SilentlyContinue | Select-Object Enabled | Format-List | Out-String
bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'hypervisorlaunchtype|vsmlaunchtype' | Out-String

Write-Output "== 2) 备份原值 =="
$backup = [pscustomobject]@{
    EnableVirtualizationBasedSecurity = (Get-ItemProperty $dg -Name EnableVirtualizationBasedSecurity -ErrorAction SilentlyContinue).EnableVirtualizationBasedSecurity
    WindowsHelloEnabled = (Get-ItemProperty $hello -Name Enabled -ErrorAction SilentlyContinue).Enabled
    HypervisorLaunchType = 'Off'
    VsmLaunchType = 'Off'
    OriginalHypervisorLaunchType = 'Auto'
    OriginalVsmLaunchType = 'absent'
}
$backup | ConvertTo-Json | Set-Content -Path (Join-Path $out 'vbs-original.json') -Encoding utf8
Write-Output "已备份到 vbs-original.json"

Write-Output "== 3) 关闭 VBS =="
Set-ItemProperty -Path $dg -Name EnableVirtualizationBasedSecurity -Type DWord -Value 0
Set-ItemProperty -Path $hello -Name Enabled -Type DWord -Value 0 -ErrorAction SilentlyContinue

Write-Output "== 4) 确保 hypervisor/vsm 启动类型为 Off =="
bcdedit /set hypervisorlaunchtype off 2>&1
bcdedit /set vsmlaunchtype off 2>&1

Write-Output "== 5) 修改后状态 =="
Get-ItemProperty $dg | Select-Object EnableVirtualizationBasedSecurity | Format-List | Out-String
Get-ItemProperty $hello -ErrorAction SilentlyContinue | Select-Object Enabled | Format-List | Out-String
bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'hypervisorlaunchtype|vsmlaunchtype' | Out-String

Stop-Transcript | Out-Null
Write-Output "DONE $log"
