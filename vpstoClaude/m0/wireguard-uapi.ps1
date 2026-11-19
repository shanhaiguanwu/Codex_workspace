[CmdletBinding(DefaultParameterSetName = 'Status')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ipaddress] $Endpoint,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateRange(1, 65535)] [int] $RemotePort,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateRange(1, 65535)] [int] $LocalPort,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [string] $PeerPublicKey,
    [Parameter(Mandatory, ParameterSetName = 'Configure')]
    [ValidateSet('ipv4', 'dual')] [string] $Mode
)

$ErrorActionPreference = 'Stop'

function Convert-WireGuardKey([string] $Key) {
    $keyBytes = [Convert]::FromBase64String($Key)
    try {
        if ($keyBytes.Length -ne 32) { throw 'Expected a 32-byte WireGuard key in Base64.' }
        [BitConverter]::ToString($keyBytes).Replace('-', '').ToLowerInvariant()
    } finally {
        [Array]::Clear($keyBytes, 0, $keyBytes.Length)
    }
}

$pipe = [IO.Pipes.NamedPipeClientStream]::new(
    '.', 'ProtectedPrefix\Administrators\WireGuard\vpstom0',
    [IO.Pipes.PipeDirection]::InOut, [IO.Pipes.PipeOptions]::Asynchronous,
    [Security.Principal.TokenImpersonationLevel]::Identification)
$reader = $null
$writer = $null
$privateKey = $null
try {
    $pipe.Connect(3000)
    $reader = [IO.StreamReader]::new($pipe, [Text.Encoding]::ASCII, $false, 1024, $true)
    $writer = [IO.StreamWriter]::new($pipe, [Text.Encoding]::ASCII, 1024, $true)
    $writer.NewLine = "`n"
    if ($PSCmdlet.ParameterSetName -eq 'Configure') {
        if ($Endpoint.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) {
            throw 'The physical WireGuard endpoint must be IPv4.'
        }
        $publicHex = Convert-WireGuardKey $PeerPublicKey
        $privateKey = Read-Host 'Test client private key (Base64)' -AsSecureString
        $secret = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($privateKey)
        try {
            $privateHex = Convert-WireGuardKey ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($secret))
            $writer.WriteLine('set=1')
            $writer.WriteLine("private_key=$privateHex")
        } finally {
            $privateHex = $null
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secret)
        }
        $writer.WriteLine("listen_port=$LocalPort")
        $writer.WriteLine('replace_peers=true')
        $writer.WriteLine("public_key=$publicHex")
        $writer.WriteLine("endpoint=${Endpoint}:${RemotePort}")
        $writer.WriteLine('persistent_keepalive_interval=5')
        $writer.WriteLine('allowed_ip=0.0.0.0/0')
        if ($Mode -eq 'dual') { $writer.WriteLine('allowed_ip=::/0') }
    } else {
        $writer.WriteLine('get=1')
    }
    $writer.WriteLine('')
    $writer.Flush()

    $result = $null
    $summary = @()
    for ($index = 0; $index -lt 40; $index++) {
        $read = $reader.ReadLineAsync()
        if (!$read.Wait(3000)) { throw 'WireGuard UAPI response timed out.' }
        $line = $read.Result
        if ($null -eq $line) { throw 'WireGuard UAPI closed unexpectedly.' }
        if ($line -eq '') { break }
        if ($line -match '^errno=(-?\d+)$') {
            $result = $Matches[1]
        } elseif ($line -match '^(listen_port|last_handshake_time_sec|rx_bytes|tx_bytes)=\d+$') {
            $summary += $line
        }
    }
    if ($index -eq 40 -or $result -ne '0') { throw 'WireGuard UAPI did not confirm success.' }
    [DateTime]::UtcNow.ToString('o') + ' wireguard-uapi-ok'
    $summary
} finally {
    $pipe.Dispose()
    if ($null -ne $writer) {
        try { $writer.Dispose() } catch [IO.IOException] {} catch [ObjectDisposedException] {}
    }
    if ($null -ne $reader) { $reader.Dispose() }
    if ($null -ne $privateKey) { $privateKey.Dispose() }
}
