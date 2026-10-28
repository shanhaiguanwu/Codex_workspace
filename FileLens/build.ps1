$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) { throw '找不到 .NET Framework C# 编译器。' }
& $compiler /nologo /target:winexe "/win32icon:$PSScriptRoot\Assets\FileLens.ico" /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll "/out:$PSScriptRoot\FileLens.exe" "$PSScriptRoot\FileLens.cs"
if ($LASTEXITCODE -ne 0) { throw '编译失败。' }
Write-Host '已生成 FileLens.exe'
