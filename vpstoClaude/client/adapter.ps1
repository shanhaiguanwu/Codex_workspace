param(
    [Parameter(Mandatory)] [ValidateSet('configure', 'verify', 'routes')] [string] $Mode,
    [Parameter(Mandatory)] [ipaddress] $Endpoint,
    [string] $Address4,
    [string] $Dns,
    [string] $Address6
)

$ErrorActionPreference = 'Stop'
if ($Endpoint.AddressFamily -ne 'InterNetwork') { throw 'Expected IPv4 endpoint.' }

# Route all IPv4 destinations through Wintun except the one immutable UDP
# endpoint. This creates no persistent route and does not write a physical adapter.
$endpointBytes = $Endpoint.GetAddressBytes()
$prefixes = for ($bit = 0; $bit -lt 32; ++$bit) {
    $octet = [int][Math]::Floor($bit / 8)
    $flag = 128 -shr ($bit % 8)
    $bytes = [byte[]]::new(4)
    for ($i = 0; $i -lt $octet; ++$i) { $bytes[$i] = $endpointBytes[$i] }
    $bytes[$octet] = (($endpointBytes[$octet] -bxor $flag) -band (256 - $flag))
    '{0}/{1}' -f [ipaddress]::new($bytes), ($bit + 1)
}
if ($Mode -eq 'routes') { $prefixes; return }
$dual = $Address6 -ne '-'
if ($dual) { $prefixes += '::/1', '8000::/1' }
$adapter = $null
for ($attempt = 0; $attempt -lt 25 -and !$adapter; $attempt++) {
    $adapter = Get-NetAdapter -Name 'vpstom0' -ErrorAction SilentlyContinue
    if (!$adapter) { Start-Sleep -Milliseconds 200 }
}
if (!$adapter -or $adapter.HardwareInterface -or $adapter.InterfaceDescription -notlike 'WireGuard Tunnel*') {
    throw 'Expected the dedicated Wintun adapter.'
}
$index = $adapter.ifIndex
if ($Mode -eq 'configure') {
    New-NetIPAddress -InterfaceIndex $index -IPAddress $Address4 -PrefixLength 32 -PolicyStore ActiveStore | Out-Null
    if ($dual) {
        Set-NetIPInterface -InterfaceIndex $index -AddressFamily IPv6 -DadTransmits 0 -PolicyStore ActiveStore
        New-NetIPAddress -InterfaceIndex $index -IPAddress $Address6 -PrefixLength 128 -PolicyStore ActiveStore | Out-Null
    }
    foreach ($prefix in $prefixes) {
        $hop = if ($prefix.Contains(':')) { '::' } else { '0.0.0.0' }
        New-NetRoute -InterfaceIndex $index -DestinationPrefix $prefix -NextHop $hop -PolicyStore ActiveStore | Out-Null
    }
    Set-DnsClientServerAddress -InterfaceIndex $index -ServerAddresses $Dns
    ([guid]$adapter.InterfaceGuid).ToString('B')
    return
}
$actual = (Get-NetRoute -InterfaceIndex $index -PolicyStore ActiveStore).DestinationPrefix
foreach ($prefix in $prefixes) {
    if ($actual -notcontains $prefix) { throw 'Tunnel route missing.' }
}
$resolver = @(Get-DnsClientServerAddress -InterfaceIndex $index -AddressFamily IPv4).ServerAddresses
if ($resolver.Count -ne 1 -or $resolver[0] -ne $Dns) { throw 'Tunnel DNS setting differs.' }
$next = @(Find-NetRoute -RemoteIPAddress $Endpoint.IPAddressToString | Where-Object DestinationPrefix)
if ($next.Count -ne 1 -or $next[0].InterfaceIndex -eq $index) { throw 'Endpoint has no non-tunnel route.' }
