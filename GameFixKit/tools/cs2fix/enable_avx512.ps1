# 清除 winload 的 XSAVE 特性移除掩码（xsaveremovefeature），让 AVX-512 的 ZMM 状态可用。
# 需管理员运行；会先备份原值；可用 restore_hypervisor.ps1 回滚。
$ErrorActionPreference = 'Continue'
$out = 'A:\A_workspace\REA-RepairMaster\cs2-fix'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$log = Join-Path $out 'enable-avx512.log'
Start-Transcript -Path $log -Force | Out-Null

Write-Output "== 1) 修改前 =="
$before = bcdedit /enum "{current}" 2>&1 | Out-String
$before | Select-String -Pattern 'xsaveremovefeature|hypervisorlaunchtype|vsmlaunchtype' | Out-String

Write-Output "== 2) 备份 BCD 存储与当前值 =="
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$export = Join-Path $out "BCD-backup-$stamp"
$r = bcdedit /export "$export" 2>&1 | Out-String
Write-Output $r
$orig = Join-Path $out 'vbs-original.json'
$obj = @{}
if (Test-Path $orig) { $obj = Get-Content $orig -Raw | ConvertFrom-Json }
$xsaveBefore = (bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'xsaveremovefeature' | Out-String)
$obj | Add-Member -NotePropertyName 'XsaveRemoveFeatureBefore' -NotePropertyValue $xsaveBefore.Trim() -Force
$obj | ConvertTo-Json | Set-Content -Path $orig -Encoding utf8

Write-Output "== 3) 设置 xsaveremovefeature = 0（不移除任何 XSAVE 特性） =="
bcdedit /set xsaveremovefeature 0 2>&1

Write-Output "== 4) 修改后 =="
bcdedit /enum "{current}" 2>&1 | Select-String -Pattern 'xsaveremovefeature|hypervisorlaunchtype|vsmlaunchtype' | Out-String

Stop-Transcript | Out-Null
Write-Output "DONE $log"
