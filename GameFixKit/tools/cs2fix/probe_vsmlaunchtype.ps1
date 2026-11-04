# 测试 vsmlaunchtype 是否受支持，并把 BCD 关键项写入文件（管理员）
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix\bcd-probe.txt'
New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
$lines = New-Object System.Collections.Generic.List[string]
function Log($s) { $lines.Add($s); Write-Host $s }

Log "===== 尝试设置 vsmlaunchtype off ====="
$r1 = bcdedit /set vsmlaunchtype off 2>&1 | Out-String
Log $r1
Log "===== bcdedit /enum {current} ====="
Log (bcdedit /enum "{current}" 2>&1 | Out-String)
Log "===== 关键 BCD 值 ====="
Log (bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'hypervisorlaunchtype|vsmlaunchtype|vsm|hypervisor' | Out-String)
Log "===== DeviceGuard 关键值 ====="
Log ((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard') | Select-Object EnableVirtualizationBasedSecurity,WasEnabledBy,Locked,RequirePlatformSecurityFeatures | Format-List | Out-String)
Log ((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\WindowsHello' -ErrorAction SilentlyContinue) | Select-Object Enabled | Format-List | Out-String)
Log "===== 开机时 Hypervisor 事件（最近 30 分钟） ====="
Log ((Get-WinEvent -FilterHashtable @{LogName='System'; StartTime=(Get-Date).AddMinutes(-30)} -MaxEvents 800 -ErrorAction SilentlyContinue |
    Where-Object { $_.ProviderName -match 'Hyper-V-Hypervisor|Hyper-V-VMMS|Hyper-V-Worker' } |
    Select-Object -First 12 TimeCreated,Id,ProviderName,@{n='Msg';e={($_.Message -replace "\s+"," ").Substring(0,[Math]::Min(120,($_.Message -replace "\s+"," ").Length))}} |
    Format-List | Out-String))
$lines | Set-Content -Path $out -Encoding utf8
Write-Host "WROTE $out"
