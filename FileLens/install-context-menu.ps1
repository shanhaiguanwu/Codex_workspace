$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'FileLens.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw '请先运行 build.ps1。' }
$key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Software\Classes\*\shell\FileLensPreview')
try {
    $key.SetValue('', '使用 FileLens 预览')
    $key.SetValue('MultiSelectModel', 'Single')
    $key.SetValue('Icon', $exe)
    $command = $key.CreateSubKey('command')
    try { $command.SetValue('', ('"{0}" "%1"' -f $exe)) } finally { $command.Dispose() }
} finally { $key.Dispose() }
Write-Host '已为当前用户安装右键菜单。Windows 11 可在“显示更多选项”中找到。'
