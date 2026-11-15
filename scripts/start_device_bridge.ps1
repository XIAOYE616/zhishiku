param([int]$Port = 8005)
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectDir '.venv311\Scripts\python.exe'
if (-not (Test-Path -LiteralPath (Join-Path $projectDir 'hardware\device.local.json'))) {
    throw '请先运行 scripts/setup_device_bridge.py 配置设备。'
}
$services = Join-Path (Split-Path -Parent $projectDir) 'services\start-local-services.ps1'
if (Test-Path -LiteralPath $services) { & $services }
$existing = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if ($existing) {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/device/health" -TimeoutSec 5
    if ($health.service -ne 'zhishiku-device') { throw "端口 $Port 被其他服务占用" }
    Write-Host "智识库硬件入口已运行，端口 $Port"
    return
}
$logDir = Join-Path $projectDir 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
Start-Process -FilePath $python `
    -ArgumentList @('-m', 'uvicorn', 'device_server:app', '--host', '0.0.0.0', '--port', "$Port", '--no-access-log') `
    -WorkingDirectory $projectDir -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'device-server-output.log') `
    -RedirectStandardError (Join-Path $logDir 'device-server-error.log') | Out-Null
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/device/health" -TimeoutSec 2
        if ($health.service -eq 'zhishiku-device') {
            Write-Host "智识库硬件入口已启动，端口 $Port"
            return
        }
    } catch { Start-Sleep -Milliseconds 500 }
}
throw '硬件入口未启动，请检查 logs/device-server-error.log'
