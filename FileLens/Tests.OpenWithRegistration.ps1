$ErrorActionPreference = 'Stop'
function Assert($condition, $message) { if (-not $condition) { throw $message } }
$registry = [Microsoft.Win32.Registry]::CurrentUser
$testRoot = 'Software\FileLensRegistrationTests\' + [Guid]::NewGuid().ToString('N')
$classes = "$testRoot\Classes"
$install = Get-Content -LiteralPath "$PSScriptRoot\install-context-menu.ps1" -Raw
$uninstall = Get-Content -LiteralPath "$PSScriptRoot\uninstall-context-menu.ps1" -Raw
function RunIsolated($script) {
    $source = $script.Replace('Software\Classes', $classes).Replace('$PSScriptRoot', ("'" + $PSScriptRoot.Replace("'", "''") + "'"))
    & ([scriptblock]::Create($source))
}
$extensions = [regex]::Matches(($install -split '\$extensions = ')[1].Split([char]10)[0], "'([^']+)'") | ForEach-Object { $_.Groups[1].Value }
$installer = Get-Content -LiteralPath "$PSScriptRoot\release\FileLens.iss" -Raw
$packaged = [regex]::Matches($installer, 'Software\\Classes\\(\.[^\\]+)\\OpenWithProgids') | ForEach-Object { $_.Groups[1].Value }
Assert ($extensions.Count -eq 21 -and -not (Compare-Object $extensions $packaged)) 'Installer and script file types must match.'
function OtherAssociations {
    foreach ($extension in $extensions) {
        foreach ($path in @("$classes\$extension", "$classes\$extension\OpenWithProgids", "Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\$extension\UserChoice")) {
            $key = $registry.OpenSubKey($path)
            if ($key) {
                try {
                    foreach ($name in ($key.GetValueNames() | Sort-Object)) {
                        if ($name -ne 'FileLens.Document') { "$path|$name|$($key.GetValue($name))" }
                    }
                } finally { $key.Dispose() }
            }
        }
    }
}
try {
$key = $registry.CreateSubKey("$classes\.pdf\OpenWithProgids")
try { $key.SetValue('OtherApp.Document', '') } finally { $key.Dispose() }
$key = $registry.CreateSubKey("$classes\.pdf")
try { $key.SetValue('', 'OtherApp.Document') } finally { $key.Dispose() }
$before = @(OtherAssociations)
RunIsolated $install
RunIsolated $install
$key = $registry.OpenSubKey("$classes\FileLens.Document\shell\open\command")
try { Assert ($key.GetValue('') -eq ('"{0}\FileLens.exe" "%1"' -f $PSScriptRoot)) 'Open command must quote the executable and original filename.' } finally { $key.Dispose() }
foreach ($extension in $extensions) {
    $key = $registry.OpenSubKey("$classes\$extension\OpenWithProgids")
    try { Assert ($key.GetValueNames() -contains 'FileLens.Document') "Missing registration: $extension" } finally { $key.Dispose() }
}
Assert (-not (Compare-Object $before @(OtherAssociations))) 'Installation changed defaults or another application.'
RunIsolated $uninstall
Assert ($null -eq $registry.OpenSubKey("$classes\FileLens.Document")) 'Uninstall left the FileLens ProgID.'
foreach ($extension in $extensions) {
    $key = $registry.OpenSubKey("$classes\$extension\OpenWithProgids")
    try { Assert ($key.GetValueNames() -notcontains 'FileLens.Document') "Uninstall left registration: $extension" } finally { $key.Dispose() }
}
Assert (-not (Compare-Object $before @(OtherAssociations))) 'Uninstallation changed defaults or another application.'
} finally { $registry.DeleteSubKeyTree($testRoot, $false) }
$classes = 'Software\Classes'
$before = @(OtherAssociations)
& "$PSScriptRoot\install-context-menu.ps1"
Assert (-not (Compare-Object $before @(OtherAssociations))) 'Actual installation changed defaults or another application.'
Write-Host 'PASS: 21 types, installer parity, quoted command, repeat install, uninstall, preserved defaults/other apps; FileLens registration installed.'
