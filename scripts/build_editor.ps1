$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $PSScriptRoot
$runtimeBin = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin'
$bundledPnpm = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\bin\fallback\pnpm.cmd'
$node = Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1
if (Test-Path (Join-Path $runtimeBin 'node.exe')) { $node = Join-Path $runtimeBin 'node.exe' }
$pnpm = Get-Command pnpm.cmd -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1
if (-not $pnpm -and (Test-Path $bundledPnpm)) { $pnpm = $bundledPnpm }
if (-not $node -or -not $pnpm) { throw '请安装 Node.js 22.12+ 与 pnpm，或在 Codex 已配置的本机环境中运行此脚本。' }
$env:PATH = (Split-Path -Parent $node) + ';' + $env:PATH
Push-Location (Join-Path $projectDir 'frontend\editor-src')
try {
    & $pnpm install --frozen-lockfile --ignore-scripts --node-linker=hoisted
    if ($LASTEXITCODE -ne 0) { throw '编辑器依赖安装失败' }
    & $node 'node_modules\vite\bin\vite.js' build
    if ($LASTEXITCODE -ne 0) { throw '编辑器构建失败' }
} finally { Pop-Location }
Write-Host '编辑器已构建至 frontend/assets/editor，刷新网页即可。'
