param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$taskProject = Split-Path -Parent $PSScriptRoot
$taskPython = Join-Path $taskProject '.venv311\Scripts\python.exe'
& 'D:\AI\services\start-local-services.ps1'
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'The existing Python 3.11 environment is missing.' }
$taskBridgeReady = $false
try { $taskBridgeReady = (Invoke-RestMethod 'http://127.0.0.1:8006/health' -TimeoutSec 3).service -eq 'zhishiku-dify' } catch { }
if (-not $taskBridgeReady) {
    if (Get-NetTCPConnection -LocalPort 8006 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 8006 is occupied by another service.' }
    $env:PYTHONIOENCODING = 'utf-8'
    Start-Process -FilePath $taskPython -ArgumentList @('-m','uvicorn','dify.bridge:app','--host','0.0.0.0','--port','8006') -WorkingDirectory $taskProject -WindowStyle Hidden -RedirectStandardOutput "$PSScriptRoot\bridge.log" -RedirectStandardError "$PSScriptRoot\bridge-error.log"
    for ($taskAttempt=0; $taskAttempt -lt 30; $taskAttempt++) {
        Start-Sleep -Seconds 1
        try { $taskBridgeReady = (Invoke-RestMethod 'http://127.0.0.1:8006/health' -TimeoutSec 2).service -eq 'zhishiku-dify'; if ($taskBridgeReady) { break } } catch { }
    }
    if (-not $taskBridgeReady) { throw 'Dify bridge did not become ready. Check dify/bridge-error.log.' }
}
& 'D:\AI\dify\Start-Dify.ps1' -NoBrowser
& (Join-Path $taskProject 'scripts\start.ps1') -NoBrowser
$taskOriginalReady = $false
for ($taskAttempt=0; $taskAttempt -lt 60; $taskAttempt++) {
    try {
        $taskOriginalReady = (Invoke-WebRequest 'http://127.0.0.1:8002/' -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200
        if ($taskOriginalReady) { break }
    } catch { }
    Start-Sleep -Seconds 1
}
if (-not $taskOriginalReady) { throw 'Original upload web page did not become ready. Check server-error.log.' }
$taskDeploymentPath = Join-Path $PSScriptRoot 'deployment.json'
if (-not $NoBrowser -and (Test-Path -LiteralPath $taskDeploymentPath)) {
    $taskDeployment = Get-Content -LiteralPath $taskDeploymentPath -Raw | ConvertFrom-Json
    Start-Process $taskDeployment.web_app_url
}
Write-Host 'Zhishiku Dify chat, bridge and original upload page are ready.'
