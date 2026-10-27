[CmdletBinding()]
param([Parameter(Mandatory=$true)][ValidateSet('InstallAndUpgrade','RestoreSparse','Cleanup')][string]$Action)
$ErrorActionPreference='Stop'
$dir=Join-Path $PSScriptRoot 'local-sparse-ready'
$certFile=Join-Path $dir 'FileLensLocalTest.cer'
$cert=New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($certFile)
$store="Cert:\LocalMachine\TrustedPeople\$($cert.Thumbprint)"
$sparse=Join-Path $dir 'FileLens.LocalTest.Sparse.1.0.1.0.msix'
$full=Join-Path $dir 'FileLens.LocalTest.1.0.2.0.msix'
$external=Join-Path $dir 'payload'
function Current { Get-AppxPackage -Name 'FileLens.LocalTest' }
function ShowState { $p=Current; if($p){$p | Select-Object Name,PackageFullName,Status | Format-List | Out-String | Write-Host}else{Write-Host '隔离包未安装。'} }
function AssertSigner([string]$file) {
 $s=Get-AuthenticodeSignature -LiteralPath $file
 if ($s.Status -ne 'Valid' -or -not $s.SignerCertificate -or $s.SignerCertificate.Thumbprint -ne $cert.Thumbprint) { throw "包的签名未通过验证：$file" }
}
function AssertVersion([string]$v) {
 $p=Current
 if(-not $p -or $p.Version.ToString() -ne $v -or $p.Status.ToString() -ne 'Ok'){ShowState;throw "隔离包不是健康的 $v。"}
}
Write-Host "隔离测试证书 SHA-256：$((Get-FileHash -LiteralPath $certFile -Algorithm SHA256).Hash)"
Write-Host '仅操作 FileLens.LocalTest，不会删除原 FileLens.Preview。'
switch($Action) {
 'InstallAndUpgrade' {
  $principal=New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  if(-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw '需要管理员 PowerShell 信任测试证书。'}
  if(Current){throw '隔离包已经存在，未覆盖。'}
  if(-not (Test-Path -LiteralPath (Join-Path $external 'FileLens.exe') -PathType Leaf)){throw '外部测试程序不存在。'}
  if(-not (Test-Path -LiteralPath $store)){Import-Certificate -FilePath $certFile -CertStoreLocation 'Cert:\LocalMachine\TrustedPeople' | Out-Null}
  AssertSigner $sparse
  AssertSigner $full
  try {Add-AppxPackage -Path $sparse -ExternalLocation $external -ErrorAction Stop;AssertVersion '1.0.1.0';ShowState}
  catch {ShowState;throw}
  try {Add-AppxPackage -Path $full -ErrorAction Stop;AssertVersion '1.0.2.0';ShowState}
  catch {ShowState;throw}
  Write-Host '稀疏包到完整包升级成功；请验证隔离右键菜单。'
 }
 'RestoreSparse' {
  AssertVersion '1.0.2.0'
  AssertSigner $sparse
  try {Add-AppxPackage -Path $sparse -ExternalLocation $external -ForceUpdateFromAnyVersion -ErrorAction Stop;AssertVersion '1.0.1.0';ShowState}
  catch {ShowState;throw}
  Write-Host '隔离包已恢复到稀疏版本；尚需确认实际菜单行为。'
 }
 'Cleanup' {
  $principal=New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  if(-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw '请使用管理员 PowerShell 清理包和证书。'}
  $p=Current
  if($p){$p | Remove-AppxPackage -ErrorAction Stop}
  if(Test-Path -LiteralPath $store){Remove-Item -LiteralPath $store -Force}
  Write-Host '隔离包及此测试证书已移除。'
 }
}
