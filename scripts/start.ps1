$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $PSScriptRoot
$pythonCandidates = @(
    (Join-Path $projectDir ".venv311\Scripts\python.exe"),
    (Join-Path $projectDir ".venv\Scripts\python.exe")
)
$python = $pythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$appUrl = "http://127.0.0.1:8002/"

if (-not $python) {
    throw "未找到 Python 虚拟环境。请先运行 .\scripts\setup.ps1。"
}

if (-not (Test-Path (Join-Path $projectDir ".env"))) {
    throw "未找到 .env。请复制 .env.example 为 .env 并填写配置。"
}

$isRunning = Get-NetTCPConnection -LocalPort 8002 -State Listen -ErrorAction SilentlyContinue
if ($isRunning) {
    Start-Process $appUrl
    exit 0
}

Start-Process `
    -FilePath $python `
    -ArgumentList "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8002" `
    -WorkingDirectory $projectDir

Start-Sleep -Seconds 2
Start-Process $appUrl
