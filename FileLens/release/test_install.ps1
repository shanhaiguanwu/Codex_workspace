[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Install','Upgrade','Downgrade','Corrupt','Recover','Cleanup')]
    [string]$Action,
    [Parameter(Mandatory = $true)] [string]$TestDirectory
)
$ErrorActionPreference = 'Stop'
$dir = (Resolve-Path -LiteralPath $TestDirectory).Path
$certFile = Join-Path $dir 'FileLensLocalTest.cer'
$packageName = 'FileLens.LocalTest'
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($certFile)
$storePath = "Cert:\LocalMachine\TrustedPeople\$($cert.Thumbprint)"
$certHash = (Get-FileHash -LiteralPath $certFile -Algorithm SHA256).Hash
function Package([string]$version) { Join-Path $dir "FileLens.LocalTest.$version.msix" }
function Current { Get-AppxPackage -Name $packageName }
function Status {
    $pkg = Current
    if ($pkg) { $pkg | Select-Object Name, PackageFullName, Status | Format-List | Out-String | Write-Host }
    else { Write-Host '隔离测试包未安装。' }
}
function AssertSigner([string]$path) {
    $sig = Get-AuthenticodeSignature -LiteralPath $path
    if (-not $sig.SignerCertificate -or $sig.SignerCertificate.Thumbprint -ne $cert.Thumbprint) { throw '签名证书不匹配。' }
    if ($sig.Status -ne 'Valid') { throw "包签名未被信任或无效：$($sig.Status) $($sig.StatusMessage)" }
}
Write-Host "测试证书 SHA-256：$certHash"
Write-Host "只操作隔离包 $packageName；现有 FileLens.Preview 不会被移除。"
switch ($Action) {
  'Install' {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Install 需要管理员 PowerShell，将证书加入本机 Trusted People。' }
    if (Current) { throw '隔离测试包已经存在，未执行安装。' }
    if (-not (Test-Path -LiteralPath $storePath)) {
      Import-Certificate -FilePath $certFile -CertStoreLocation 'Cert:\LocalMachine\TrustedPeople' | Out-Null
    }
    $file = Package '1.0.2.0'
    AssertSigner $file
    Add-AppxPackage -Path $file -ErrorAction Stop
    Status
  }
  'Upgrade' {
    $old = Current
    if (-not $old -or $old.Version.ToString() -ne '1.0.2.0' -or $old.Status.ToString() -ne 'Ok') { throw '隔离测试包不是健康的 1.0.2.0；未升级。' }
    $file = Package '1.0.3.0'
    AssertSigner $file
    try { Add-AppxPackage -Path $file -ErrorAction Stop } catch { Status; throw }
    Status
  }
  'Downgrade' {
    $old = Current
    if (-not $old -or $old.Version.ToString() -ne '1.0.3.0' -or $old.Status.ToString() -ne 'Ok') { throw '隔离测试包不是健康的 1.0.3.0；未降级。' }
    $file = Package '1.0.2.0'
    AssertSigner $file
    try { Add-AppxPackage -Path $file -ForceUpdateFromAnyVersion -ErrorAction Stop } catch { Status; throw }
    $now = Current
    Status
    if (-not $now -or $now.Version.ToString() -ne '1.0.2.0' -or $now.Status.ToString() -ne 'Ok') { throw '降级后的状态异常。' }
  }
  'Corrupt' {
    $old = Current
    if (-not $old -or $old.Version.ToString() -ne '1.0.3.0' -or $old.Status.ToString() -ne 'Ok') { throw '隔离测试包不是健康的 1.0.3.0；未测试。' }
    $file = Join-Path $dir 'FileLens.LocalTest.1.0.5.unsigned.msix'
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw '未签名的测试文件不存在。' }
    $sig = Get-AuthenticodeSignature -LiteralPath $file
    if ($sig.Status -ne 'NotSigned') { throw '测试文件不是预期的未签名包，未尝试安装。' }
    $failed = $false
    try { Add-AppxPackage -Path $file -ErrorAction Stop } catch { $failed = $true; Write-Host "安装失败，需核对下列错误是否为签名错误：$_" }
    if (-not $failed) { throw '损坏包未被拒绝；需人工检查隔离测试包状态。' }
    $now = Current
    Status
    if (-not $now -or $now.PackageFullName -ne $old.PackageFullName -or $now.Status.ToString() -ne 'Ok') { throw '损坏包失败后，旧测试包状态发生变化。' }
    Write-Host '安装失败后旧测试包仍处于 Ok。请核对错误原因；此测试不证明注册中途回滚。'
  }
  'Recover' {
    $file = Package '1.0.3.0'
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw '恢复包不存在，未删除当前测试包。' }
    AssertSigner $file
    $pkg = Current
    if ($pkg) { $pkg | Remove-AppxPackage -ErrorAction Stop }
    try { Add-AppxPackage -Path $file -ErrorAction Stop } catch { Status; throw }
    $restored = Current
    Status
    if (-not $restored -or $restored.Version.ToString() -ne '1.0.3.0' -or $restored.Status.ToString() -ne 'Ok') { throw '恢复后测试包状态异常。' }
  }
  'Cleanup' {
    $pkg = Current
    if ($pkg) { $pkg | Remove-AppxPackage -ErrorAction Stop }
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (Test-Path -LiteralPath $storePath) {
      if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw '隔离包已移除；请使用管理员 PowerShell 再次运行 Cleanup 移除测试证书。' }
      Remove-Item -LiteralPath $storePath -Force
    }
    Write-Host '隔离测试包及其本机测试证书已移除。'
  }
}
