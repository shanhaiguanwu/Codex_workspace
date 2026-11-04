# 收集 BCD 完整配置与 VBS/Hello 相关配置（管理员运行，输出到文件）
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix\bcd-full.txt'
New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
Start-Transcript -Path $out -Force | Out-Null
Write-Output "===== bcdedit /enum {current} ====="
bcdedit /enum "{current}" 2>&1 | Out-String
Write-Output "===== bcdedit /enum {bootmgr} ====="
bcdedit /enum "{bootmgr}" 2>&1 | Out-String
Write-Output "===== bcdedit /enum all | grep 关键项 ====="
bcdedit /enum all 2>&1 | Select-String -Pattern "identifier|vsmlaunchtype|hypervisorlaunchtype|vsm|hypervisor" | Out-String
Write-Output "===== DeviceGuard 注册表 ====="
Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard' | Format-List * | Out-String
Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\WindowsHello' -ErrorAction SilentlyContinue | Format-List * | Out-String
Write-Output "===== 组策略 DeviceGuard ====="
Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeviceGuard' -ErrorAction SilentlyContinue | Format-List * | Out-String
Write-Output "===== msinfo32 关键项（文本导出再过滤） ====="
$msinfo = "$env:TEMP\msinfo-vbs.txt"
Start-Process msinfo32.exe -ArgumentList "/report", $msinfo, "/categories", "+System Summary" -Wait
if (Test-Path $msinfo) { Get-Content $msinfo | Select-String -Pattern "Virtualization|虚拟化|Hyper-V|Device Guard|Credential" | Out-String }
Stop-Transcript | Out-Null
Write-Output "DONE"
