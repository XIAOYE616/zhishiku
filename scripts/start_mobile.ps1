param([switch]$NoBrowser,[switch]$ConfigureFirewall,[int]$Port=8006)
$ErrorActionPreference='Stop'
$mobileProject=Split-Path -Parent $PSScriptRoot
$mobilePython=Join-Path $mobileProject '.venv311\Scripts\python.exe'
if(-not (Test-Path -LiteralPath $mobilePython)){throw '未找到项目 .venv311 Python 环境。'}
New-Item -ItemType Directory -Path (Join-Path $mobileProject 'logs') -Force | Out-Null
& (Join-Path $PSScriptRoot 'start.ps1') -NoBrowser
# Check identity as well as the listening port; never proxy to an unrelated service.
$mobileBackend=Invoke-RestMethod 'http://127.0.0.1:8002/openapi.json' -TimeoutSec 15
if(-not $mobileBackend.paths.'/api/plans' -or -not $mobileBackend.paths.'/api/chat/stream'){throw '8002 不是所需的智识库服务。'}
$mobileListener=Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if($mobileListener){
    $mobileProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$($mobileListener[0].OwningProcess)"
    if($mobileProcess.CommandLine -notlike '*scripts/mobile_gateway.py*'){throw "端口 $Port 被其他程序占用。"}
    if($mobileListener[0].LocalAddress -in @('127.0.0.1','::1')){throw '手机入口仅监听本机，请关闭该入口后重新运行本脚本。'}
}else{
    Start-Process -FilePath $mobilePython -ArgumentList @('-u','scripts/mobile_gateway.py','--port',"$Port") -WorkingDirectory $mobileProject -WindowStyle Hidden -RedirectStandardOutput (Join-Path $mobileProject 'logs/mobile-output.log') -RedirectStandardError (Join-Path $mobileProject 'logs/mobile-error.log') | Out-Null
    for($mobileAttempt=0;$mobileAttempt -lt 30;$mobileAttempt++){
        try{$mobileHealth=Invoke-RestMethod "http://127.0.0.1:$Port/mobile/health" -TimeoutSec 2;if($mobileHealth.service -eq 'zhishiku-mobile'){break}}catch{}
        Start-Sleep -Milliseconds 500
    }
}
$mobileHealth=Invoke-RestMethod "http://127.0.0.1:$Port/mobile/health" -TimeoutSec 5
if($mobileHealth.service -ne 'zhishiku-mobile'){throw '手机入口启动失败，请查看 logs/mobile-error.log。'}
if($ConfigureFirewall){
    $mobileAdmin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if(-not $mobileAdmin){throw '配置防火墙需要管理员 PowerShell，请以管理员身份加 -ConfigureFirewall 运行。'}
    $mobileOwner=(Get-NetTCPConnection -State Listen -LocalPort $Port | Select-Object -First 1).OwningProcess
    $mobileExecutable=(Get-CimInstance Win32_Process -Filter "ProcessId=$mobileOwner").ExecutablePath
    $mobileRule=@{Direction='Inbound';Action='Allow';Protocol='TCP';LocalPort=$Port;Program=$mobileExecutable;Profile=@('Private','Public');RemoteAddress='LocalSubnet';Enabled='True'}
    if(Get-NetFirewallRule -Name 'Zhishiku-Mobile-LAN' -ErrorAction SilentlyContinue){Set-NetFirewallRule -Name 'Zhishiku-Mobile-LAN' @mobileRule | Out-Null}else{New-NetFirewallRule -Name 'Zhishiku-Mobile-LAN' -DisplayName '智识库手机网页版（局域网）' @mobileRule | Out-Null}
}
$mobileIndexes=@(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up' | Select-Object -ExpandProperty InterfaceIndex)
$mobileAddresses=@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceIndex -in $mobileIndexes -and $_.IPAddress -notmatch '^(127\.|169\.254\.)'} | Sort-Object @{Expression={if($_.InterfaceAlias -match 'Wi-Fi|WLAN|无线'){0}else{1}}})
Write-Host "电脑预览：http://127.0.0.1:$Port/mobile/"
foreach($mobileAddress in $mobileAddresses){
    $mobileUrl="http://$($mobileAddress.IPAddress):$Port/mobile/"
    Write-Host "手机地址（$($mobileAddress.InterfaceAlias)）：$mobileUrl"
}
if($mobileAddresses.Count){
    $mobileUrl="http://$($mobileAddresses[0].IPAddress):$Port/mobile/"
    & $mobilePython (Join-Path $PSScriptRoot 'mobile_qr.py') $mobileUrl (Join-Path $mobileProject 'logs/mobile-connect.html')
    if($LASTEXITCODE -ne 0){throw '二维码生成失败，请查看说明并安装 qrcode。'}
    if(-not $NoBrowser){Start-Process (Join-Path $mobileProject 'logs/mobile-connect.html')}
}elseif(-not $NoBrowser){Start-Process "http://127.0.0.1:$Port/mobile/"}
Write-Host '手机和电脑需连接同一 Wi-Fi，使用原有账号登录。电脑 IP 变化后重新运行本脚本。'
