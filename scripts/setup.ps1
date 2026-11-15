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
& $python -m pip install -r (Join-Path $projectDir "requirements.txt") `
    --extra-index-url "https://www.paddlepaddle.org.cn/packages/stable/cu126/" `
    --extra-index-url "https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/onnxruntime-cuda-12/pypi/simple/"

# Other packages (notably Torch/torchaudio) may pull CUDA 13 wheels into the
# shared nvidia package directories. Re-assert Paddle's CUDA 12.6 runtime last.
& $python -m pip uninstall -y `
    nvidia-cudnn-cu13 nvidia-cublas nvidia-cuda-nvrtc nvidia-cuda-runtime `
    nvidia-cufft nvidia-nvjitlink 2>$null
# The Paddle 3.3.1 Windows GPU wheel reports cuDNN 9.9 at runtime.
& $python -m pip install --force-reinstall --no-deps `
    "paddlepaddle-gpu==3.3.1" `
    "nvidia-cuda-runtime-cu12==12.6.77" `
    "nvidia-cudnn-cu12==9.9.0.52" `
    "nvidia-cublas-cu12==12.6.4.1" `
    "nvidia-cufft-cu12==11.3.0.4" `
    "nvidia-curand-cu12==10.3.7.77" `
    "nvidia-cusolver-cu12==11.7.1.2" `
    "nvidia-cusparse-cu12==12.5.4.2" `
    "nvidia-nvjitlink-cu12==12.9.86" `
    --extra-index-url "https://www.paddlepaddle.org.cn/packages/stable/cu126/"

& $python -m pip install --force-reinstall --no-deps `
    "onnxruntime-gpu==1.19.2" `
    --index-url "https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/onnxruntime-cuda-12/pypi/simple/"

Write-Host "依赖安装完成。下一步：复制 .env.example 为 .env，并填写 API Key 和 MySQL 配置。" -ForegroundColor Green
