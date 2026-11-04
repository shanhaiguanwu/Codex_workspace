# 回滚 CS2 修复：恢复 VBS + hypervisor 启动配置（需管理员，运行后重启）
$ErrorActionPreference = 'Continue'
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix'
$orig = Join-Path $out 'vbs-original.json'
Write-Host "== 恢复 hypervisorlaunchtype =="
bcdedit /set hypervisorlaunchtype auto 2>&1
# 若曾设置过 vsmlaunchtype，则删除（恢复“原本不存在”的状态）
$enum = bcdedit /enum "{current}" 2>&1 | Out-String
if ($enum -match 'vsmlaunchtype') { bcdedit /deletevalue vsmlaunchtype 2>&1 }

Write-Host "== 恢复 xsaveremovefeature（原始 -8 掩码） =="
$xsv = bcdedit /enum "{current}" 2>&1 | Out-String
if ($xsv -match 'xsaveremovefeature') {
    bcdedit /set xsaveremovefeature 18446744073709551608 2>&1
    Write-Host "已恢复 xsaveremovefeature=-8（移除此前的 0 设置）"
}
Write-Host "== 恢复 VBS 注册表 =="
$dg = 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard'
$hello = "$dg\Scenarios\WindowsHello"
$vbs = 1; $helloEnabled = 1
if (Test-Path $orig) {
    $b = Get-Content $orig -Raw | ConvertFrom-Json
    if ($null -ne $b.EnableVirtualizationBasedSecurity) { $vbs = [int]$b.EnableVirtualizationBasedSecurity }
    if ($null -ne $b.WindowsHelloEnabled) { $helloEnabled = [int]$b.WindowsHelloEnabled }
}
Set-ItemProperty -Path $dg -Name EnableVirtualizationBasedSecurity -Type DWord -Value $vbs
Set-ItemProperty -Path $hello -Name Enabled -Type DWord -Value $helloEnabled -ErrorAction SilentlyContinue
bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'hypervisorlaunchtype|vsmlaunchtype' | Out-String
Get-ItemProperty $dg | Select-Object EnableVirtualizationBasedSecurity | Format-List | Out-String
Write-Host ""
Write-Host "完成。重启后 Hyper-V/VBS/WSL2/Docker/Sandbox/Windows Hello ESS 恢复；AVX-512 会再次被屏蔽，CS2 可能继续崩溃。"
Read-Host "按回车退出"

