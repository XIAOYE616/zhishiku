$ErrorActionPreference = "Stop"

$projectDir = Split-Path -Parent $PSScriptRoot
$venvDir = Join-Path $projectDir ".venv"

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "没有找到 Python Launcher (py)。请安装 Python 3.11 并在安装时勾选 Python Launcher。"
}

& py -3.11 -c "import sys" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "需要 Python 3.11。请先安装 Python 3.11，再重新运行此脚本。"
}

if (-not (Test-Path $venvDir)) {
    & py -3.11 -m venv $venvDir
}

$python = Join-Path $venvDir "Scripts\python.exe"
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $projectDir "requirements.txt")

Write-Host "依赖安装完成。下一步：复制 .env.example 为 .env，并填写 API Key 和 MySQL 配置。" -ForegroundColor Green
