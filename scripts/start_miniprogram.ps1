param([switch]$ConfigureFirewall)
$ErrorActionPreference = 'Stop'
$taskProjectDir = Split-Path -Parent $PSScriptRoot
$taskPython = Join-Path $taskProjectDir '.venv311\Scripts\python.exe'
if (-not (Test-Path $taskPython)) { $taskPython = Join-Path $taskProjectDir '.venv\Scripts\python.exe' }
if (-not (Test-Path $taskPython)) { throw '没有找到项目 Python 环境。' }
& (Join-Path $PSScriptRoot 'start.ps1') -NoBrowser
$taskListener = Get-NetTCPConnection -LocalPort 8004 -State Listen -ErrorAction SilentlyContinue
if ($taskListener) {
    $taskProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $($taskListener[0].OwningProcess)"
    if (-not $taskProcess.CommandLine -or $taskProcess.CommandLine -notlike '*scripts*miniprogram_proxy.py*') { throw '端口 8004 被其他应用占用，请先检查。' }
} else {
    Start-Process -FilePath $taskPython -ArgumentList @('-u', 'scripts/miniprogram_proxy.py') -WorkingDirectory $taskProjectDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $taskProjectDir 'miniprogram-proxy-output.log') -RedirectStandardError (Join-Path $taskProjectDir 'miniprogram-proxy-error.log')
    for ($taskAttempt = 0; $taskAttempt -lt 15; $taskAttempt++) {
        if (Get-NetTCPConnection -LocalPort 8004 -State Listen -ErrorAction SilentlyContinue) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not (Get-NetTCPConnection -LocalPort 8004 -State Listen -ErrorAction SilentlyContinue)) { throw '局域网入口启动失败，请查看 miniprogram-proxy-error.log。' }
}
if ($ConfigureFirewall) {
    $taskAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $taskAdmin) { throw '配置防火墙需要管理员 PowerShell；请以管理员身份运行并加 -ConfigureFirewall。' }
    $taskLiveListener = Get-NetTCPConnection -LocalPort 8004 -State Listen | Select-Object -First 1
    $taskLiveProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $($taskLiveListener.OwningProcess)"
    if (-not $taskLiveProcess.ExecutablePath -or $taskLiveProcess.CommandLine -notlike '*scripts*miniprogram_proxy.py*') { throw '无法确认正在运行的演示入口，未修改防火墙。' }
    # Virtual environments can delegate to another interpreter; match the real process.
    $taskRuleSettings = @{
        Direction = 'Inbound'; Action = 'Allow'; Protocol = 'TCP'; LocalPort = 8004
        Program = $taskLiveProcess.ExecutablePath; Profile = @('Private', 'Public')
        RemoteAddress = 'LocalSubnet'; Enabled = 'True'
    }
    if (Get-NetFirewallRule -Name 'Zhishiku-MiniProgram-Demo' -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -Name 'Zhishiku-MiniProgram-Demo' @taskRuleSettings | Out-Null
    } else {
        New-NetFirewallRule -Name 'Zhishiku-MiniProgram-Demo' -DisplayName '智识库小程序局域网演示' @taskRuleSettings | Out-Null
    }
}
Write-Host '开发者工具默认地址：http://127.0.0.1:8002'
Write-Host '手机请在小程序“我的”里填写下面的电脑地址（与电脑连接同一网络）：'
$taskLanAddresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127\.|169\.254\.)' -and $_.PrefixOrigin -ne 'WellKnown' })
$taskLanAddresses | ForEach-Object { Write-Host "  http://$($_.IPAddress):8004" }
$taskPhysicalIndexes = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up' | Select-Object -ExpandProperty InterfaceIndex)
$taskPreferredLan = $taskLanAddresses | Where-Object { $_.InterfaceIndex -in $taskPhysicalIndexes } | Select-Object -First 1
if ($taskPreferredLan) {
    $taskDemoConfig = @{ lanBaseUrl = "http://$($taskPreferredLan.IPAddress):8004" } | ConvertTo-Json -Compress
    [System.IO.File]::WriteAllText((Join-Path $taskProjectDir 'miniprogram\demo.config.js'), "module.exports = $taskDemoConfig;`n", [System.Text.UTF8Encoding]::new($false))
    Write-Host '已更新手机默认地址，电脑 IP 改变后请重新编译并生成预览。'
}
Write-Host '仅支持局域网调试，电脑关机后服务不可用。'
Write-Host '需要防火墙规则时，以管理员运行：.\scripts\start_miniprogram.ps1 -ConfigureFirewall'
