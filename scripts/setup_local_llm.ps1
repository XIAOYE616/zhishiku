$ErrorActionPreference = "Stop"

# 首次部署本地 Ollama 模型。脚本可重复执行：已安装的模型不会再次下载。
$projectDir = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $projectDir ".env"
# 模型目录：优先取环境变量，其次沿用旧版本默认位置，最后落到用户目录。
$modelDir = if ($env:OLLAMA_MODELS) {
    $env:OLLAMA_MODELS
} elseif (Test-Path 'D:\OllamaModels') {
    'D:\OllamaModels'
} else {
    Join-Path $env:USERPROFILE 'OllamaModels'
}

function Get-ProjectSetting([string]$Name, [string]$Fallback) {
    if (-not (Test-Path $envFile)) { return $Fallback }
    $line = Get-Content $envFile -ErrorAction SilentlyContinue |
        Where-Object { $_ -match "^\s*$Name\s*=\s*(.+?)\s*$" } |
        Select-Object -First 1
    if ($line) { return (($line -replace "^\s*$Name\s*=\s*", "").Trim()) }
    return $Fallback
}

function Get-OllamaTags {
    try {
        return Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    } catch {
        return $null
    }
}

$ollamaCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
$ollama = if ($ollamaCommand) { $ollamaCommand.Source } else {
    Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
}
if (-not (Test-Path $ollama)) {
    throw "未找到 Ollama。请先从 https://ollama.com/download/windows 安装 Ollama。"
}

New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", $modelDir, "User")
$env:OLLAMA_MODELS = $modelDir
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_KEEP_ALIVE = Get-ProjectSetting "LOCAL_LLM_KEEP_ALIVE" "10m"

if (-not (Get-OllamaTags)) {
    Write-Host "正在启动 Ollama 服务..."
    Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
    for ($attempt = 1; $attempt -le 30; $attempt++) {
        Start-Sleep -Seconds 1
        if (Get-OllamaTags) { break }
    }
}
if (-not (Get-OllamaTags)) {
    throw "Ollama 服务启动失败，请确认 11434 端口未被占用。"
}

$models = @(
    (Get-ProjectSetting "LOCAL_LLM_MODEL" "qwen2.5:3b"),
    (Get-ProjectSetting "OLLAMA_AGENT_MODEL" "qwen2.5:3b")
) | Where-Object { $_ } | Select-Object -Unique

$tags = Get-OllamaTags
$installed = @($tags.models | ForEach-Object { if ($_.name) { $_.name } else { $_.model } })
foreach ($model in $models) {
    if ($installed -contains $model) {
        Write-Host "模型已存在：$model"
        continue
    }
    Write-Host "开始下载模型：$model（首次可能需要较长时间）"
    & $ollama pull $model
    if ($LASTEXITCODE -ne 0) { throw "模型下载失败：$model" }
}

Write-Host "本地模型准备完成。模型目录：$modelDir" -ForegroundColor Green
Write-Host "以后启动项目可直接运行：.\scripts\start.ps1"
