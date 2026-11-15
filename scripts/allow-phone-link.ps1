# Run as administrator. Allows the ESP32-S3 to reach the phone link port on the
# private (home/office) network only; public networks stay blocked.
param([int]$Port = 8891)
$ErrorActionPreference = 'Stop'
$resultPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs\phone-firewall-result.json'
New-Item -ItemType Directory -Path (Split-Path -Parent $resultPath) -Force | Out-Null
try {
    $identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw '需要管理员权限才能创建防火墙规则。'
    }
    $ruleName = "Zhishiku-Phone-Link-TCP-$Port"
    if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) {
        @{ok=$true;rule=$ruleName;port=$Port;note='规则已存在'} | ConvertTo-Json |
            Set-Content -LiteralPath $resultPath -Encoding UTF8
        Write-Host "规则 $ruleName 已存在，无需重复创建。"
        return
    }
    New-NetFirewallRule -Name $ruleName -DisplayName "Zhishiku phone link TCP $Port" `
        -Description "ESP32-S3 phone bridge; only the local subnet on private networks." `
        -Enabled True -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
        -RemoteAddress LocalSubnet -Profile Private -EdgeTraversalPolicy Block | Out-Null
    @{ok=$true;rule=$ruleName;port=$Port;profile='Private';remote='LocalSubnet'} | ConvertTo-Json |
        Set-Content -LiteralPath $resultPath -Encoding UTF8
    Write-Host "已放行私有网络 TCP $Port（仅本子网）。"
} catch {
    @{ok=$false;error=$_.Exception.Message} | ConvertTo-Json |
        Set-Content -LiteralPath $resultPath -Encoding UTF8
    Write-Error $_.Exception.Message
    exit 1
}
