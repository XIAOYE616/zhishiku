# Run as administrator; only permit this demo endpoint on the current hotspot.
$ErrorActionPreference = 'Stop'
$resultPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs\device-firewall-result.json'
try {
    $identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Administrator permission is required for the firewall rule.'
    }
    $localIp = '10.227.86.106'
    $remoteNetwork = '10.227.86.0/24'
    if (-not (Get-NetIPAddress -IPAddress $localIp -AddressFamily IPv4 -ErrorAction SilentlyContinue)) {
        throw 'The hotspot address has changed; refusing to apply an outdated rule.'
    }
    $ruleName = 'Zhishiku-CSK6-Hotspot-TCP-8005'
    if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) {
        throw 'The named rule already exists; inspect it before changing it.'
    }
    New-NetFirewallRule -Name $ruleName -DisplayName 'Zhishiku CSK6 hotspot TCP 8005' `
        -Description 'CSK6 LAN demo endpoint; only 10.227.86.0/24 to 10.227.86.106 TCP 8005.' `
        -Enabled True -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8005 `
        -LocalAddress $localIp -RemoteAddress $remoteNetwork -Profile Public,Private `
        -EdgeTraversalPolicy Block | Out-Null
    @{ok=$true;rule=$ruleName;local_address=$localIp;remote_network=$remoteNetwork;port=8005} |
        ConvertTo-Json | Set-Content -LiteralPath $resultPath -Encoding UTF8
} catch {
    @{ok=$false;error=$_.Exception.Message} | ConvertTo-Json |
        Set-Content -LiteralPath $resultPath -Encoding UTF8
    exit 1
}
