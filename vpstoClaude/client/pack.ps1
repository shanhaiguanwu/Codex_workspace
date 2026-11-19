param(
    [Parameter(Mandatory)] [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')] [string] $Version,
    [Parameter(Mandatory)] [string] $WireGuard,
    [Parameter(Mandatory)] [ValidatePattern('^[a-fA-F0-9]{64}$')] [string] $WireGuardSha256,
    [Parameter(Mandatory)] [string] $Wintun,
    [Parameter(Mandatory)] [ValidatePattern('^[a-fA-F0-9]{64}$')] [string] $WintunSha256,
    [Parameter(Mandatory)] [string] $Notices,
    [Parameter(Mandatory)] [string] $BuildInfo
)
$ErrorActionPreference = 'Stop'
if ((Get-FileHash -LiteralPath $WireGuard).Hash -ne $WireGuardSha256 -or
    (Get-FileHash -LiteralPath $Wintun).Hash -ne $WintunSha256) { throw 'Transport dependency hash mismatch.' }
$signature = Get-AuthenticodeSignature -LiteralPath $Wintun
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'WireGuard LLC') {
    throw 'Wintun publisher signature could not be verified.'
}
$noticeFiles = @(Get-ChildItem -LiteralPath $Notices -File)
foreach ($name in 'WireGuard-go-LICENSE.txt','Wintun-LICENSE.txt','MyIP-LICENSE.txt') {
    if ($noticeFiles.Name -notcontains $name) { throw "Missing third-party notice: $name" }
}
Get-Content -LiteralPath $BuildInfo -Raw | ConvertFrom-Json -ErrorAction Stop | Out-Null
$build = Join-Path $PSScriptRoot 'build'
$package = Join-Path $build "vpstoClaude-$Version"
$archive = "$package.zip"
if ((Test-Path -LiteralPath $package) -or (Test-Path -LiteralPath $archive)) { throw 'A versioned candidate cannot be overwritten.' }
New-Item -ItemType Directory -Path $package | Out-Null
foreach ($name in 'm0-lock.exe','vps-service.exe','vpstoClaude.exe','adapter.ps1','claude-probe.mjs') {
    Copy-Item -LiteralPath (Join-Path $build $name) -Destination $package
}
foreach ($name in 'deploy.ps1','INSTALL.md','profile.example.json') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $package
}
Copy-Item -LiteralPath $WireGuard -Destination (Join-Path $package 'wireguard-go.exe')
Copy-Item -LiteralPath $Wintun -Destination (Join-Path $package 'wintun.dll')
Copy-Item -LiteralPath $BuildInfo -Destination (Join-Path $package 'BUILD-INFO.json')
$licenseDirectory = New-Item -ItemType Directory -Path (Join-Path $package 'licenses')
foreach ($notice in $noticeFiles) { Copy-Item -LiteralPath $notice.FullName -Destination $licenseDirectory.FullName }
$entries = [ordered]@{}
Get-ChildItem -LiteralPath $package -Recurse -File | Sort-Object FullName | ForEach-Object {
    $relative = $_.FullName.Substring($package.Length + 1).Replace('\', '/')
    $entries[$relative] = (Get-FileHash -LiteralPath $_.FullName).Hash
}
$manifest = Join-Path $package 'SHA256SUMS.json'
[ordered]@{version=$Version; files=$entries} | ConvertTo-Json | Set-Content -LiteralPath $manifest -Encoding UTF8
Compress-Archive -Path (Join-Path $package '*') -DestinationPath $archive
$hashes = Get-FileHash -LiteralPath $archive, $manifest
$hashes | ForEach-Object { '{0}  {1}' -f $_.Hash.ToLowerInvariant(), (Split-Path -Leaf $_.Path) } |
    Set-Content -LiteralPath "$archive.sha256" -Encoding ASCII
$hashes
