param([switch]$NoBrowser,[switch]$ConfigureFirewall,[int]$Port=8443)
$ErrorActionPreference='Stop'
$secureProject=Split-Path -Parent $PSScriptRoot
$securePython=Join-Path $secureProject '.venv311\Scripts\python.exe'
& (Join-Path $PSScriptRoot 'start_mobile.ps1') -NoBrowser -ConfigureFirewall:$ConfigureFirewall
$secureIndexes=@(Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | Select-Object -ExpandProperty InterfaceIndex)
$secureAddresses=@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceIndex -in $secureIndexes -and $_.IPAddress -notmatch '^(127\.|169\.254\.)'} | Sort-Object @{Expression={if($_.InterfaceAlias -match 'WLAN|Wi-Fi|无线'){0}else{1}}})
$secureIPs=@($secureAddresses | Select-Object -ExpandProperty IPAddress)
$secureBefore=if(Test-Path (Join-Path $secureProject 'hardware/.tls/server.pem')){(Get-FileHash (Join-Path $secureProject 'hardware/.tls/server.pem')).Hash}else{''}
& $securePython (Join-Path $PSScriptRoot 'setup_mobile_https.py') @secureIPs
if($LASTEXITCODE -ne 0){throw 'HTTPS 证书生成失败。'}
$secureUserSid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
foreach($securePrivateName in @('root-ca.key','server.key')){
    $securePrivatePath=Join-Path $secureProject "hardware/.tls/$securePrivateName"
    & icacls.exe $securePrivatePath /inheritance:r /grant:r "*$($secureUserSid):(F)" 'SYSTEM:(F)' | Out-Null
    if($LASTEXITCODE -ne 0){throw '无法限制本地证书私钥权限，未继续启动 HTTPS。'}
}
$secureCert=Join-Path $secureProject 'hardware/.tls/root-ca.cer'
# Trust only the public local CA in this Windows user's certificate store.
& certutil.exe -user -addstore Root $secureCert | Out-Null
if($LASTEXITCODE -ne 0){throw 'Windows 当前账号未能信任根证书，请按交付说明安装。'}
$secureAfter=(Get-FileHash (Join-Path $secureProject 'hardware/.tls/server.pem')).Hash
$secureListener=Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if($secureListener){
    $secureProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$($secureListener.OwningProcess)"
    if($secureProcess.CommandLine -notlike '*scripts/mobile_gateway.py*'){throw "HTTPS 端口 $Port 被其他应用占用。"}
    if($secureBefore -ne $secureAfter){Stop-Process -Id $secureListener.OwningProcess;$secureListener=$null}
}
if(-not $secureListener){
    Start-Process -FilePath $securePython -ArgumentList @('-u','scripts/mobile_gateway.py','--port',"$Port",'--cert','hardware/.tls/server.pem','--key','hardware/.tls/server.key') -WorkingDirectory $secureProject -WindowStyle Hidden -RedirectStandardOutput (Join-Path $secureProject 'logs/mobile-https-output.log') -RedirectStandardError (Join-Path $secureProject 'logs/mobile-https-error.log') | Out-Null
    Start-Sleep -Seconds 1
}
if($ConfigureFirewall){
    $secureOwner=(Get-NetTCPConnection -State Listen -LocalPort $Port | Select-Object -First 1).OwningProcess
    $secureExecutable=(Get-CimInstance Win32_Process -Filter "ProcessId=$secureOwner").ExecutablePath
    if(-not (Get-NetFirewallRule -Name 'Zhishiku-Mobile-HTTPS' -ErrorAction SilentlyContinue)){
        New-NetFirewallRule -Name 'Zhishiku-Mobile-HTTPS' -DisplayName '智识库手机 HTTPS（局域网）' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -Program $secureExecutable -Profile Private,Public -RemoteAddress LocalSubnet | Out-Null
    }
}
$secureHealthJson=& $securePython -c 'import ssl,urllib.request,sys; print(urllib.request.urlopen(sys.argv[1],context=ssl.create_default_context(cafile=sys.argv[2]),timeout=8).read().decode())' "https://127.0.0.1:$Port/mobile/health" (Join-Path $secureProject 'hardware/.tls/root-ca.pem')
if($LASTEXITCODE -ne 0){throw 'HTTPS 证书链或服务校验失败。'}
$secureHealth=$secureHealthJson | ConvertFrom-Json
if($secureHealth.service -ne 'zhishiku-mobile'){throw 'HTTPS 入口校验失败。'}
if($secureIPs.Count){
    $secureUrl="https://$($secureIPs[0]):$Port/mobile/"
    $secureDownload="http://$($secureIPs[0]):8006/mobile/certificate.cer"
    & $securePython (Join-Path $PSScriptRoot 'mobile_qr.py') $secureUrl (Join-Path $secureProject 'logs/mobile-secure-connect.html') $secureDownload
    Write-Host "手机 HTTPS：$secureUrl"
    Write-Host "手机安装公开根证书：$secureDownload"
    if(-not $NoBrowser){Start-Process (Join-Path $secureProject 'logs/mobile-secure-connect.html')}
}
Write-Host '电脑当前账号已信任本地根证书。手机仍需安装并信任根证书后才能录音。'
