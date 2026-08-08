$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $PSScriptRoot
$pythonCandidates = @(
    (Join-Path $projectDir ".venv311\Scripts\python.exe"),
    (Join-Path $projectDir ".venv\Scripts\python.exe")
)
$python = $pythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$redisServer = Get-Command redis-server -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Source -First 1

if (-not $redisServer -and (Test-Path "C:\Redis\redis-server.exe")) {
    $redisServer = "C:\Redis\redis-server.exe"
}
$appUrl = "http://127.0.0.1:8002/"
$redisOutputLog = Join-Path $projectDir "redis-output.log"
$redisErrorLog = Join-Path $projectDir "redis-error.log"
$celeryOutputLog = Join-Path $projectDir "celery-worker-output.log"
$celeryErrorLog = Join-Path $projectDir "celery-worker-error.log"
$serverOutputLog = Join-Path $projectDir "server-output.log"
$serverErrorLog = Join-Path $projectDir "server-error.log"

function Test-ListeningPort([int]$Port) {
    return $null -ne (Get-NetTCPConnection `
        -LocalPort $Port `
        -State Listen `
        -ErrorAction SilentlyContinue
    )
}

if (-not $python) {
    throw "Python virtual environment not found."
}

if (-not (Test-Path (Join-Path $projectDir ".env"))) {
    throw ".env file not found."
}

if (-not (Test-ListeningPort 6379)) {
    if (-not $redisServer) {
        throw "Redis server not found. Install Redis and add redis-server to PATH, or place it at C:\Redis\redis-server.exe."
    }

    Start-Process `
        -FilePath $redisServer `
        -WorkingDirectory (Split-Path -Parent $redisServer) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $redisOutputLog `
        -RedirectStandardError $redisErrorLog

    Start-Sleep -Seconds 2
}

if (-not (Test-ListeningPort 6379)) {
    throw "Redis startup failed. Check redis-error.log."
}

$celeryRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -like "*worker.celery_app:celery_app*"
    }

if (-not $celeryRunning) {
    Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "-m", "celery",
            "-A", "worker.celery_app:celery_app",
            "worker",
            "--loglevel=INFO",
            "--pool=solo"
        ) `
        -WorkingDirectory $projectDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $celeryOutputLog `
        -RedirectStandardError $celeryErrorLog
}

if (-not (Test-ListeningPort 8002)) {
    Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "-m", "uvicorn", "main:app",
            "--host", "127.0.0.1",
            "--port", "8002"
        ) `
        -WorkingDirectory $projectDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $serverOutputLog `
        -RedirectStandardError $serverErrorLog

    Start-Sleep -Seconds 3
}

Start-Process $appUrl
