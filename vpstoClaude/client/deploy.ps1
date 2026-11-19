param(
    [Parameter(Mandatory)] [ValidateSet('install', 'profile', 'recover', 'upgrade', 'rollback', 'uninstall')] [string] $Action,
    [string] $Profile,
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')] [string] $Version,
    [ValidatePattern('^[a-fA-F0-9]{64}$')] [string] $ManifestSha256,
    [string] $InstalledDirectory
)

$ErrorActionPreference = 'Stop'
$serviceName = 'vpstoClaudeClient'
$installRoot = Join-Path $env:ProgramFiles 'vpstoClaude'
$data = Join-Path $env:ProgramData 'vpstoClaude'
$principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run in an elevated local terminal.' }
$service = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
$files = @('m0-lock.exe','vps-service.exe','vpstoClaude.exe','adapter.ps1','deploy.ps1','claude-probe.mjs','wireguard-go.exe','wintun.dll')

function Read-OwnPolicy([string] $Directory) {
    $state = & (Join-Path $Directory 'm0-lock.exe') status
    if ($LASTEXITCODE -ne 0 -or -not ($state -match 'M0-policy-absent')) {
        throw 'Protection is active or unavailable. Use local recovery first.'
    }
}

function Verify-OwnedDirectory([string] $Directory) {
    if (!$Directory) { throw 'Specify the installed version directory.' }
    $item = Get-Item -LiteralPath $Directory
    if ($item.Parent.FullName -ne $installRoot -or $item.Name -notmatch '^\d+\.\d+\.\d+$' -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected version directory.' }
    $item.FullName
}

function Verify-Package([string] $Directory) {
    if (!$Version -or !$ManifestSha256) { throw 'Supply version and the trusted manifest SHA-256.' }
    $manifest = Join-Path $Directory 'SHA256SUMS.json'
    if ((Get-FileHash -LiteralPath $manifest).Hash -ne $ManifestSha256) { throw 'Manifest hash mismatch.' }
    $inventory = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    if ($inventory.version -ne $Version) { throw 'Version mismatch.' }
    foreach ($name in $files) {
        $entry = $inventory.files.PSObject.Properties[$name]
        if (!$entry -or (Get-FileHash -LiteralPath (Join-Path $Directory $name)).Hash -ne $entry.Value) {
            throw "File hash mismatch: $name"
        }
    }
}

function Install-Version {
    Verify-Package $PSScriptRoot
    if ((Test-Path -LiteralPath $installRoot) -and
        ((Get-Item -LiteralPath $installRoot).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected install root.' }
    $target = Join-Path $installRoot $Version
    if (Test-Path -LiteralPath $target) { throw 'A version directory cannot be overwritten.' }
    New-Item -ItemType Directory -Path $target | Out-Null
    foreach ($name in $files) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $target $name)
        Unblock-File -LiteralPath (Join-Path $target $name)
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS.json') -Destination $target
    $target
}

if ($Action -ne 'install') {
    if ($service -and $service.Status -ne 'Stopped') { throw 'Stop the control service first.' }
    $installed = Verify-OwnedDirectory $InstalledDirectory
}

switch ($Action) {
    'install' {
        if ($service -or (Test-Path -LiteralPath $data)) { throw 'Existing installation requires the maintenance path.' }
        Verify-Package $PSScriptRoot
        Read-OwnPolicy $PSScriptRoot
        $target = Install-Version
        $security = [Security.AccessControl.DirectorySecurity]::new()
        $security.SetSecurityDescriptorSddlForm('O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
        [void][IO.Directory]::CreateDirectory($data, $security)
        $arguments = @{ Name=$serviceName; DisplayName='vpstoClaude Windows Control'; StartupType='Automatic'
            BinaryPathName= ('"{0}"' -f (Join-Path $target 'vps-service.exe')) }
        New-Service @arguments | Out-Null
        $target
    }
    'profile' {
        if (!$service -or !$Profile) { throw 'Install the service and provide a profile JSON file.' }
        Read-OwnPolicy $installed
        Add-Type -AssemblyName System.Security, System.Runtime.Serialization
        [void][Reflection.Assembly]::LoadFrom((Join-Path $installed 'vps-service.exe'))
        $document = [VpsClient.Files].GetMethod('Read').MakeGenericMethod([VpsClient.Profile]).Invoke($null, @((Resolve-Path -LiteralPath $Profile).Path))
        $document.Validate()
        $secret = Read-Host 'Client WireGuard private key (Base64)' -AsSecureString
        $key = $null
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
        try {
            $key = [VpsClient.Profile]::Key([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr))
            $stored = [VpsClient.StoredProfile]::new()
            $stored.Profile = $document
            $stored.ProtectedKey = [Security.Cryptography.ProtectedData]::Protect($key, $null, 'LocalMachine')
            [void][VpsClient.Files].GetMethod('Write').MakeGenericMethod([VpsClient.StoredProfile]).Invoke(
                $null, @((Join-Path $data 'configuration.json'), $stored))
        } finally {
            if ($null -ne $key) { [Array]::Clear($key, 0, $key.Length) }
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
            $secret.Dispose()
        }
    }
    'recover' {
        if (!(Test-Path -LiteralPath $data)) { throw 'The protected data directory is missing.' }
        if ((Read-Host 'Direct Internet access may resume. Type RECOVER VPS to continue') -cne 'RECOVER VPS') { return }
        $marker = Join-Path $data 'intent.json.offline-recovery'
        $stream = [IO.File]::Open($marker, 'OpenOrCreate', 'Write', 'None')
        try { $stream.Flush($true) } finally { $stream.Dispose() }
        & (Join-Path $installed 'm0-lock.exe') recover
        if ($LASTEXITCODE -ne 0) { throw 'Recovery remains pending.' }
    }
    { $_ -in 'upgrade','rollback' } {
        if (!$service) { throw 'An existing stopped service is required.' }
        Read-OwnPolicy $installed
        if ($Action -eq 'upgrade') { $target = Install-Version }
        else {
            $target = Verify-OwnedDirectory (Join-Path $installRoot $Version)
            Verify-Package $target
        }
        $binary = Join-Path $target 'vps-service.exe'
        $definition = Get-CimInstance Win32_Service -Filter "Name='$serviceName'"
        $changed = Invoke-CimMethod -InputObject $definition -MethodName Change -Arguments @{ PathName = ('"{0}"' -f $binary) }
        if ($changed.ReturnValue -ne 0) { throw 'Service path update failed. Previous version was retained.' }
        $target
    }
    'uninstall' {
        Read-OwnPolicy $installed
        if ((Read-Host 'Type REMOVE VPS to unregister the stopped service') -cne 'REMOVE VPS') { return }
        if ($service) {
            & sc.exe delete $serviceName
            if ($LASTEXITCODE -ne 0) { throw 'Service removal failed.' }
        }
        'Version files and protected configuration retained for rollback.'
    }
}
