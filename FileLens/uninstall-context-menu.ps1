$ErrorActionPreference = 'Stop'
$parent = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\Classes\*\shell', $true)
if ($null -ne $parent) {
    try { $parent.DeleteSubKeyTree('FileLensPreview', $false) } finally { $parent.Dispose() }
}
$classes = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Software\Classes', $true)
if ($null -ne $classes) {
    try {
        foreach ($extension in $classes.GetSubKeyNames()) {
            if (-not $extension.StartsWith('.')) { continue }
            $key = $classes.OpenSubKey("$extension\OpenWithProgids", $true)
            if ($null -ne $key) {
                try { $key.DeleteValue('FileLens.Document', $false) } finally { $key.Dispose() }
            }
        }
        $classes.DeleteSubKeyTree('FileLens.Document', $false)
    } finally { $classes.Dispose() }
}
if (-not ('FileLens.AssociationNotification' -as [type])) {
    Add-Type 'namespace FileLens { public static class AssociationNotification { [System.Runtime.InteropServices.DllImport("shell32.dll")] public static extern void SHChangeNotify(uint change, uint flags, System.IntPtr item1, System.IntPtr item2); } }'
}
[FileLens.AssociationNotification]::SHChangeNotify(0x08000000, 0x1000, [IntPtr]::Zero, [IntPtr]::Zero)
Write-Host '已移除 FileLens 右键菜单及“打开方式”注册，保留其他应用和默认关联。'
