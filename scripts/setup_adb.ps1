# Downloads Google's official platform-tools (adb) next to the project.
# No administrator rights are required for a per-user download.
param(
    [string]$Destination = (Join-Path $env:LOCALAPPDATA 'Android\platform-tools'),
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
$url = 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip'
$zip = Join-Path $env:TEMP 'platform-tools-latest-windows.zip'

if ((Test-Path -LiteralPath (Join-Path $Destination 'adb.exe')) -and -not $Force) {
    Write-Host "adb 已存在：$(Join-Path $Destination 'adb.exe')"
    & (Join-Path $Destination 'adb.exe') version
    return
}

Write-Host "下载 $url …"
Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
if (Test-Path -LiteralPath $Destination) {
    Remove-Item -LiteralPath $Destination -Recurse -Force
}
$staging = Join-Path $env:TEMP ('platform-tools-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $staging -Force
$extracted = Join-Path $staging 'platform-tools'
if (-not (Test-Path -LiteralPath (Join-Path $extracted 'adb.exe'))) {
    throw '解压后未找到 adb.exe，请手动从 developer.android.com 安装。'
}
New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force | Out-Null
Move-Item -LiteralPath $extracted -Destination $Destination
Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue

& (Join-Path $Destination 'adb.exe') version
Write-Host "`n已安装到 $Destination"
Write-Host "请在 .env 中设置：PHONE_ADB_PATH=$Destination\adb.exe"
