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
$key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Software\Classes\FileLens.Document')
try {
    $key.SetValue('', 'FileLens 文件预览')
    $application = $key.CreateSubKey('Application')
    try { $application.SetValue('ApplicationName', 'FileLens') } finally { $application.Dispose() }
    $icon = $key.CreateSubKey('DefaultIcon')
    try { $icon.SetValue('', ('"{0}",0' -f $exe)) } finally { $icon.Dispose() }
    $command = $key.CreateSubKey('shell\open\command')
    try { $command.SetValue('', ('"{0}" "%1"' -f $exe)) } finally { $command.Dispose() }
} finally { $key.Dispose() }
$extensions = '.txt','.md','.log','.json','.xml','.csv','.tsv','.html','.htm','.pdf','.png','.jpg','.jpeg','.gif','.webp','.doc','.docx','.xls','.xlsx','.ppt','.pptx'
foreach ($extension in $extensions) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey("Software\Classes\$extension\OpenWithProgids")
    try { $key.SetValue('FileLens.Document', '', [Microsoft.Win32.RegistryValueKind]::String) } finally { $key.Dispose() }
}
if (-not ('FileLens.AssociationNotification' -as [type])) {
    Add-Type 'namespace FileLens { public static class AssociationNotification { [System.Runtime.InteropServices.DllImport("shell32.dll")] public static extern void SHChangeNotify(uint change, uint flags, System.IntPtr item1, System.IntPtr item2); } }'
}
[FileLens.AssociationNotification]::SHChangeNotify(0x08000000, 0x1000, [IntPtr]::Zero, [IntPtr]::Zero)
Write-Host '已为当前用户安装右键菜单，并将 FileLens 加入常用文档、图片和文本的“打开方式”。默认应用未更改。'
