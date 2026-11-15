param([string]$ExpectedLocalIp = '172.17.71.106', [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$address = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ExpectedLocalIp -ErrorAction SilentlyContinue
if (-not $address -or @($address).Count -ne 1) { throw 'Expected LAN address is absent or ambiguous. Recheck the current network first.' }
$address = @($address)[0]
$adapter = Get-NetAdapter -InterfaceIndex $address.InterfaceIndex
if ($adapter.Status -ne 'Up' -or -not $adapter.HardwareInterface) { throw 'Expected address must belong to an active physical adapter.' }
$ipBytes = [Net.IPAddress]::Parse($ExpectedLocalIp).GetAddressBytes()
$netBytes = [byte[]]::new(4)
for ($i=0; $i -lt 4; $i++) {
    $bits = [Math]::Min(8, [Math]::Max(0, $address.PrefixLength - 8*$i))
    $mask = if ($bits -eq 0) { 0 } else { (255 -shl (8-$bits)) -band 255 }
    $netBytes[$i] = $ipBytes[$i] -band $mask
}
$network = ([Net.IPAddress]::new($netBytes)).ToString() + '/' + $address.PrefixLength
$listener = Get-NetTCPConnection -State Listen -LocalPort 8005 | Select-Object -First 1
$owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
if ($owner.CommandLine -notlike '*device_server:app*' -or -not $owner.ExecutablePath) { throw 'Port 8005 is not the expected device server.' }
$health = Invoke-RestMethod 'http://127.0.0.1:8005/api/device/health' -TimeoutSec 5
if ($health.service -ne 'zhishiku-device') { throw 'Unexpected device service.' }
$details = @{local_address=$ExpectedLocalIp;remote_network=$network;port=8005;program=$owner.ExecutablePath;interface=$adapter.Name}
if ($CheckOnly) { $details | ConvertTo-Json; return }
$identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run this script from an administrator PowerShell window.' }
$ruleName = 'Zhishiku-CSK6-LAN-TCP-8005'
$description = 'Zhishiku current-LAN device endpoint; managed by repair_device_lan_firewall.ps1'
$existing = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
if ($existing -and $existing.Description -ne $description) { throw 'Unknown existing rule with this name; stop without changing it.' }
if ($existing) {
    $backup = @{rule=$existing | Select-Object Name,Description,Enabled,Profile,Direction,Action;address=$existing | Get-NetFirewallAddressFilter | Select-Object LocalAddress,RemoteAddress;port=$existing | Get-NetFirewallPortFilter | Select-Object Protocol,LocalPort;application=$existing | Get-NetFirewallApplicationFilter | Select-Object Program}
    $backup | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $projectDir ('logs/device-firewall-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.json')) -Encoding UTF8
    Set-NetFirewallRule -Name $ruleName -Description $description -Enabled True -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8005 -LocalAddress $ExpectedLocalIp -RemoteAddress $network -Program $owner.ExecutablePath -Profile Private,Public -EdgeTraversalPolicy Block | Out-Null
} else {
    New-NetFirewallRule -Name $ruleName -DisplayName 'Zhishiku CSK6 current LAN TCP 8005' -Description $description -Enabled True -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8005 -LocalAddress $ExpectedLocalIp -RemoteAddress $network -Program $owner.ExecutablePath -Profile Private,Public -EdgeTraversalPolicy Block | Out-Null
}
$details.ok = $true
$details.rule = $ruleName
$details | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $projectDir 'logs/device-current-firewall-result.json') -Encoding UTF8
$details | ConvertTo-Json
