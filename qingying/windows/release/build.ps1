#requires -Version 7.0
[CmdletBinding()]
param(
    [string]$Flutter = 'flutter',
    [string]$InnoSetup,
    [string]$VcRuntimeDirectory,
    [ValidateRange(1, 2147483647)]
    [int]$BuildNumber
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path

function Find-InnoSetup {
    $command = Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($command) { return $command.Source }
    foreach ($root in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if (!$root) { continue }
        foreach ($version in @('Inno Setup 7', 'Inno Setup 6')) {
            $path = Join-Path $root "$version/ISCC.exe"
            if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
        }
    }
    throw 'Inno Setup compiler not found. Pass -InnoSetup with the path to ISCC.exe.'
}

function Find-VcRuntime {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
    if (Test-Path -LiteralPath $vswhere -PathType Leaf) {
        $visualStudio = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath |
            Select-Object -First 1
        if ($visualStudio) {
            $runtime = Get-ChildItem -LiteralPath (Join-Path $visualStudio 'VC/Redist/MSVC') -Directory -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -match '^\d+\.\d+\.\d+$' } |
                Sort-Object { [version]$_.Name } -Descending |
                ForEach-Object { Join-Path $_.FullName 'x64/Microsoft.VC143.CRT' } |
                Where-Object { Test-Path -LiteralPath $_ -PathType Container } |
                Select-Object -First 1
            if ($runtime) { return $runtime }
        }
    }
    throw 'Visual C++ x64 Redistributable files not found. Pass -VcRuntimeDirectory with the x64 CRT directory.'
}

function Add-PluginJunctions {
    # Flutter has already resolved the package paths when its symlink operation fails.
    $plugins = (Get-Content -LiteralPath '.flutter-plugins-dependencies' -Raw | ConvertFrom-Json).plugins.windows
    $directory = New-Item -ItemType Directory -Path 'windows/flutter/ephemeral/.plugin_symlinks' -Force
    foreach ($plugin in $plugins) {
        if ($plugin.name -notmatch '^[a-z][a-z0-9_]+$' -or
            !(Test-Path -LiteralPath $plugin.path -PathType Container)) {
            throw 'Unexpected Windows plugin metadata.'
        }
        $junction = Join-Path $directory.FullName $plugin.name
        if (!(Test-Path -LiteralPath $junction)) {
            New-Item -ItemType Junction -Path $junction -Target $plugin.path | Out-Null
        }
    }
}

if (!$InnoSetup) { $InnoSetup = Find-InnoSetup }
if (!$VcRuntimeDirectory) { $VcRuntimeDirectory = Find-VcRuntime }
$InnoSetup = (Resolve-Path -LiteralPath $InnoSetup).Path
$VcRuntimeDirectory = (Resolve-Path -LiteralPath $VcRuntimeDirectory).Path
if (Test-Path -LiteralPath $Flutter -PathType Leaf) {
    $Flutter = (Resolve-Path -LiteralPath $Flutter).Path
}

$versionMatch = [regex]::Match(
    (Get-Content -LiteralPath (Join-Path $project 'pubspec.yaml') -Raw),
    '(?m)^version:[ \t]*(?<version>\d+\.\d+\.\d+)(?:\+\d+)?[ \t]*\r?$'
)
if (!$versionMatch.Success) { throw 'Set a stable version (x.y.z or x.y.z+build) in pubspec.yaml.' }
$version = $versionMatch.Groups['version'].Value

Push-Location -LiteralPath $project
try {
    $pubOutput = @(& $Flutter pub get --enforce-lockfile 2>&1)
    $pubStatus = $LASTEXITCODE
    $pubOutput | ForEach-Object { Write-Host $_ }
    if ($pubStatus -ne 0) {
        if (($pubOutput -join "`n") -notmatch 'Building with plugins requires symlink support') {
            throw "flutter pub get failed with exit code $pubStatus."
        }
        Add-PluginJunctions
        & $Flutter pub get --enforce-lockfile
        if ($LASTEXITCODE -ne 0) { throw 'Flutter plugin registration failed after creating local junctions.' }
    }

    $flutterArgs = @('build', 'windows', '--release', '--no-pub', '--dart-define=PUBLIC_BUILD=true')
    if ($PSBoundParameters.ContainsKey('BuildNumber')) { $flutterArgs += "--build-number=$BuildNumber" }
    & $Flutter @flutterArgs
    if ($LASTEXITCODE -ne 0) { throw "Windows release build failed with exit code $LASTEXITCODE." }

    $build = (Resolve-Path -LiteralPath 'build/windows/x64').Path
    $release = Join-Path $build 'runner/Release'
    $outputRoot = (New-Item -ItemType Directory -Path 'build/windows/installer' -Force).FullName
    $stage = New-Item -ItemType Directory -Path (Join-Path $outputRoot "stage-$([guid]::NewGuid())")
    try {
        $payload = (New-Item -ItemType Directory -Path (Join-Path $stage.FullName 'payload')).FullName
        # The upstream ANGLE archive also contains unused debug zlib.dll. Only ship these files.
        $runtimeFiles = @(
            'qingying.exe', 'flutter_windows.dll', 'file_selector_windows_plugin.dll',
            'media_kit_libs_windows_video_plugin.dll', 'media_kit_video_plugin.dll',
            'sqlite3.dll', 'libmpv-2.dll', 'd3dcompiler_47.dll',
            'libEGL.dll', 'libGLESv2.dll', 'vk_swiftshader.dll', 'vulkan-1.dll'
        )
        foreach ($file in $runtimeFiles) {
            Copy-Item -LiteralPath (Join-Path $release $file) -Destination $payload
        }
        Copy-Item -LiteralPath (Join-Path $release 'data') -Destination $payload -Recurse
        foreach ($file in @('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')) {
            Copy-Item -LiteralPath (Join-Path $VcRuntimeDirectory $file) -Destination $payload
        }
        Copy-Item -LiteralPath (Join-Path $build 'libmpv/licenses') -Destination (Join-Path $payload 'libmpv-licenses') -Recurse
        Copy-Item -LiteralPath (Join-Path $build 'libmpv/BUILDINFO.txt') -Destination (Join-Path $payload 'libmpv-BUILDINFO.txt')
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'licenses') -Destination (Join-Path $payload 'ANGLE-licenses') -Recurse
        $notice = Join-Path $PSScriptRoot 'THIRD-PARTY-NOTICES.txt'
        Copy-Item -LiteralPath $notice -Destination $payload

        $installer = "Qingying-$version-windows-x64-setup.exe"
        & $InnoSetup /Qp "/O$($stage.FullName)" "/DAppVersionText=$version" "/DPayloadDir=$payload" (Join-Path $PSScriptRoot 'Qingying.iss')
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE." }

        $package = Join-Path $stage.FullName $installer
        $digest = (Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash.ToLowerInvariant()
        $destination = (New-Item -ItemType Directory -Path (Join-Path $outputRoot $version) -Force).FullName
        Move-Item -LiteralPath $package -Destination (Join-Path $destination $installer) -Force
        "$digest  $installer" | Set-Content -LiteralPath (Join-Path $destination 'SHA256SUMS.txt') -Encoding ascii
        Copy-Item -LiteralPath $notice -Destination $destination -Force
        Write-Host "Installer: $(Join-Path $destination $installer)"
    } finally {
        $resolvedStage = (Resolve-Path -LiteralPath $stage.FullName).Path
        if ((Split-Path -Parent $resolvedStage) -eq $outputRoot -and
            (Split-Path -Leaf $resolvedStage) -like 'stage-*') {
            Remove-Item -LiteralPath $resolvedStage -Recurse -Force
        }
    }
} finally {
    Pop-Location
}
