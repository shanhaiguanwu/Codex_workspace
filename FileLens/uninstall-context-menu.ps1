$ErrorActionPreference = 'Stop'
$parent = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\Classes\*\shell', $true)
if ($null -ne $parent) {
    try { $parent.DeleteSubKeyTree('FileLensPreview', $false) } finally { $parent.Dispose() }
}
Write-Host '已移除 FileLens 右键菜单。'
