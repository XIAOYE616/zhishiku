param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $PSScriptRoot
$localServicesStarter = Join-Path (Split-Path -Parent $projectDir) 'services\start-local-services.ps1'
if (Test-Path $localServicesStarter) {
    & $localServicesStarter
}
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
$ollamaUrl = "http://127.0.0.1:11434"
$localModel = "qwen2.5:3b"
$ollamaOutputLog = Join-Path $projectDir "ollama-output.log"
$ollamaErrorLog = Join-Path $projectDir "ollama-error.log"
$redisOutputLog = Join-Path $projectDir "redis-output.log"
$redisErrorLog = Join-Path $projectDir "redis-error.log"
$celeryOutputLog = Join-Path $projectDir "celery-worker-output.log"
$celeryErrorLog = Join-Path $projectDir "celery-worker-error.log"
$documentCeleryOutputLog = Join-Path $projectDir "document-worker-output.log"
$documentCeleryErrorLog = Join-Path $projectDir "document-worker-error.log"
$serverOutputLog = Join-Path $projectDir "server-output.log"
$serverErrorLog = Join-Path $projectDir "server-error.log"

function Test-ListeningPort([int]$Port) {
    return $null -ne (Get-NetTCPConnection `
        -LocalPort $Port `
        -State Listen `
        -ErrorAction SilentlyContinue
    )
}

function Get-ProjectSetting([string]$Name, [string]$Fallback) {
    $line = Get-Content (Join-Path $projectDir ".env") -ErrorAction SilentlyContinue |
        Where-Object { $_ -match "^\s*$Name\s*=\s*(.+?)\s*$" } |
        Select-Object -First 1
    if ($line) {
        return (($line -replace "^\s*$Name\s*=\s*", "").Trim())
    }
    return $Fallback
}

function Get-OllamaTags {
    try {
        return Invoke-RestMethod -Uri "$ollamaUrl/api/tags" -TimeoutSec 3
    } catch {
        return $null
    }
}

if (-not $python) {
    throw "未找到 Python 虚拟环境（.venv311 或 .venv）。"
}

if (-not (Test-Path (Join-Path $projectDir ".env"))) {
    throw "未找到 .env 文件。"
}

$localModel = Get-ProjectSetting "LOCAL_LLM_MODEL" $localModel

# ---------- Ollama 检查与启动 ----------
if ((Get-ProjectSetting 'LLM_PROVIDER' 'deepseek') -eq 'ollama') {
$ollamaCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
$ollama = if ($ollamaCommand) { $ollamaCommand.Source } else {
    Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
}
if (-not (Test-Path $ollama)) {
    throw "未找到 Ollama。请先运行 .\scripts\setup_local_llm.ps1 或安装 Ollama。"
}

if (-not (Get-OllamaTags)) {
    # 按用户级环境变量启动，保证模型从 D:\OllamaModels 加载。
    $env:OLLAMA_MODELS = [Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User")
    if (-not $env:OLLAMA_MODELS) { $env:OLLAMA_MODELS = "D:\OllamaModels" }
    $env:OLLAMA_NUM_PARALLEL = "1"
    $env:OLLAMA_KEEP_ALIVE = "10m"

    Start-Process `
        -FilePath $ollama `
        -ArgumentList "serve" `
        -WorkingDirectory (Split-Path -Parent $ollama) `
        -WindowStyle Hidden `
        -RedirectStandardOutput $ollamaOutputLog `
        -RedirectStandardError $ollamaErrorLog

    for ($attempt = 1; $attempt -le 20; $attempt++) {
        Start-Sleep -Seconds 1
        if (Get-OllamaTags) { break }
    }
}

$ollamaTags = Get-OllamaTags
if (-not $ollamaTags) {
    throw "Ollama 服务启动失败，请检查 ollama-error.log。"
}

$installedModels = @($ollamaTags.models | ForEach-Object {
    if ($_.name) { $_.name } else { $_.model }
})
if ($installedModels -notcontains $localModel) {
    throw "本地模型 $localModel 尚未下载，请先运行 .\scripts\setup_local_llm.ps1。"
}

# ---------- GPU 热度保持器 ----------
# 显卡驱动异常：空闲约1分钟后推理速度骤降约3倍，连续请求时正常。
# 此脚本每25秒发送一次极小推理请求，让显卡保持热度，演示问答始终流畅。
# 修复显卡驱动（重装 NVIDIA 驱动）后，可删除本段和 gpu_warm_keeper.py。
$warmKeeper = Join-Path $PSScriptRoot "gpu_warm_keeper.py"
$keeperRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -like "*gpu_warm_keeper.py*"
    }
if ((Test-Path $warmKeeper) -and (-not $keeperRunning)) {
    Start-Process `
        -FilePath $python `
        -ArgumentList @("`"$warmKeeper`"", "11434", "25", "`"$localModel`"") `
        -WorkingDirectory $projectDir `
        -WindowStyle Hidden
    Write-Host "已启动 GPU 热度保持器（显卡驱动异常的临时对策）。"
}

# ---------- Redis ----------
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

# ---------- Celery 普通队列 ----------
$celeryRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -like "*worker.celery_app:celery_app*" -and
        $_.CommandLine -notlike "*document_gpu*"
    }

if (-not $celeryRunning) {
    Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "-m", "celery",
            "-A", "worker.celery_app:celery_app",
            "worker",
            "--hostname=general@%h",
            "--loglevel=INFO",
            "--pool=solo"
        ) `
        -WorkingDirectory $projectDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $celeryOutputLog `
        -RedirectStandardError $celeryErrorLog
}

# ---------- Celery document_gpu 队列 ----------
$documentWorkerRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -like "*worker.celery_app:celery_app*document_gpu*"
    }

if (-not $documentWorkerRunning) {
    Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "-m", "celery",
            "-A", "worker.celery_app:celery_app",
            "worker",
            "--hostname=document@%h",
            "-Q", "document_gpu",
            "-c", "1",
            "--loglevel=INFO",
            "--pool=solo"
        ) `
        -WorkingDirectory $projectDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $documentCeleryOutputLog `
        -RedirectStandardError $documentCeleryErrorLog
}

# ---------- FastAPI ----------
if (Test-ListeningPort 8002) {
    Write-Host "提示：端口 8002 已有应用服务在运行，本脚本将直接复用。"
    Write-Host "      若该服务是由 AI 助手会话临时托管的，关闭会话后会停止；"
    Write-Host "      建议先关闭对应会话，再重新运行本脚本，让服务成为独立进程。"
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

    $serverReady = $false
    for ($attempt = 1; $attempt -le 60; $attempt++) {
        Start-Sleep -Seconds 1
        if (Test-ListeningPort 8002) {
            $serverReady = $true
            break
        }
    }
    if (-not $serverReady) {
        throw "应用服务未在 60 秒内启动，请检查 server-error.log。"
    }
}

if (-not $NoBrowser) { Start-Process $appUrl }
