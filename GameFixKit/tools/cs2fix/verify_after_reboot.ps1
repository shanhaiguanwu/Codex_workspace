# 重启后验证：hypervisor/VBS 是否已关闭 + AVX-512 是否恢复可用（可双击 verify_after_reboot.cmd）
$ErrorActionPreference = 'Continue'
$root = 'D:\Projects\OpenSource\GameFixKit'
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix\after-reboot.txt'
New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
$env:PYTHONUTF8 = '1'
$lines = New-Object System.Collections.Generic.List[string]

function Add-Line($s) { $lines.Add($s); Write-Host $s }

Add-Line "===== CS2 / AVX-512 修复后验证  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ====="
Add-Line ""
Add-Line "[1] 虚拟化状态（预期 HypervisorPresent = False、VBS 非 2）"
$cs = Get-CimInstance Win32_ComputerSystem
Add-Line ("    HypervisorPresent = " + $cs.HypervisorPresent)
$dg = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
Add-Line ("    VirtualizationBasedSecurityStatus = " + $(if ($dg) { $dg.VirtualizationBasedSecurityStatus } else { 'N/A' }))
Add-Line ""
Add-Line "[2] AVX-512 能力探测（预期 AVX512F=True、IsProcessorFeaturePresent=True、XCR0 含 ZMM）"
$probe = & python "$root\tools\avx512_probe.py" 2>&1
$probe | ForEach-Object { Add-Line ("    " + $_) }
Add-Line ""
Add-Line "[3] 受控指令验证（预期：指令可执行，不再出现 0xC000001D）"
$trap = & python "$root\tools\avx512_trap_probe.py" 2>&1
$trap | ForEach-Object { Add-Line ("    " + $_) }
Add-Line ""
$ok = (($probe -join "`n") -match 'IsProcessorFeaturePresent\(AVX512F\) = True') -and (($trap -join "`n") -match 'AVX-512 指令可正常执行')
if ($ok) {
    Add-Line "结论: AVX-512 已恢复 → CS2 应该可以启动了。"
} else {
    Add-Line "结论: AVX-512 仍不可用（hypervisor 仍在，或还有其它屏蔽层）。"
    Add-Line "下一步: 把本文件内容带回会话，我继续排查。"
}
Add-Line ""
Add-Line "提示: 想恢复 Hyper-V/VBS 时双击 restore_hypervisor.cmd（管理员，需重启）。"
$lines | Set-Content -Path $out -Encoding utf8
Write-Host ""
Write-Host "结果已写入: $out"
Start-Process notepad.exe $out

if ($ok) {
    $ans = Read-Host "是否现在启动 CS2 验证？(Y/N)"
    if ($ans -match '^[Yy]') {
        Start-Process "steam://rungameid/730"
        Write-Host "已请求启动 CS2（Steam 若未运行会自动启动）。"
    }
}
