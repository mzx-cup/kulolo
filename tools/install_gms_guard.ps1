<#
.SYNOPSIS
  给 LK7k 装一个开机自启的 GMS 守护（Windows 登录后自动在后台跑，无窗口）。

.DESCRIPTION
  tools/gms_guard.py 负责「GMS 被重新启用就再禁一次 + 踢掉 ZTP 恢复出厂界面」。
  本脚本把它挂到当前用户的「启动」文件夹，登录即后台运行，不需要管理员权限。

  为什么不用计划任务：/sc onlogon 的任务创建需要管理员；
  启动文件夹不需要，效果一样（登录后拉起，隐藏窗口）。

.PARAMETER Status
  只查看当前是否已安装 / 守护是否在跑，不做任何修改。

.PARAMETER Uninstall
  删掉启动项（正在跑的进程请自己到任务管理器结束 pythonw.exe）。

.EXAMPLE
  pwsh -File tools\install_gms_guard.ps1
  pwsh -File tools\install_gms_guard.ps1 -Status
  pwsh -File tools\install_gms_guard.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [switch]$Status,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$GuardPy  = Join-Path $PSScriptRoot 'gms_guard.py'
$LogDir   = Join-Path $RepoRoot '_gms_guard'
$Startup  = [Environment]::GetFolderPath('Startup')
$Shortcut = Join-Path $Startup 'LK7k GMS Guard.lnk'

function Get-Pythonw {
    # 优先用和 python.exe 同目录的 pythonw.exe，避免弹黑窗。
    $candidates = @()
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd) { $candidates += (Join-Path (Split-Path -Parent $pyCmd.Source) 'pythonw.exe') }
    $candidates += 'C:\Program Files\Python312\pythonw.exe'
    foreach ($c in $candidates) { if (Test-Path $c) { return $c } }
    throw '找不到 pythonw.exe，请确认 Python 已正确安装。'
}

function Get-GuardProcess {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like '*gms_guard.py*' }
}

if ($Status) {
    Write-Host '== GMS 守护状态 =='
    if (Test-Path $Shortcut) { Write-Host ("  启动项   : " + $Shortcut) }
    else                     { Write-Host '  启动项   : 未安装' }
    $procs = Get-GuardProcess
    if ($procs) {
        foreach ($p in $procs) {
            Write-Host ("  守护进程 : PID " + $p.ProcessId + "  启动于 " + $p.CreationDate)
        }
    } else {
        Write-Host '  守护进程 : 未运行'
    }
    $log = Join-Path $LogDir 'guard.log'
    if (Test-Path $log) {
        Write-Host '  最近日志 :'
        Get-Content $log -Tail 8 -Encoding UTF8 | ForEach-Object { Write-Host ("    " + $_) }
    }
    return
}

if ($Uninstall) {
    if (Test-Path $Shortcut) {
        Remove-Item $Shortcut -Force
        Write-Host ("[OK] 已删除启动项: " + $Shortcut)
    } else {
        Write-Host '[..] 启动项本来就不存在'
    }
    $procs = Get-GuardProcess
    if ($procs) {
        Write-Host '[!] 守护进程还在跑，可手动结束：'
        foreach ($p in $procs) { Write-Host ("    Stop-Process -Id " + $p.ProcessId) }
    }
    return
}

# ---- 安装 ----
if (-not (Test-Path $GuardPy)) { throw ("找不到 " + $GuardPy) }
if (-not (Test-Path $Startup)) { New-Item -ItemType Directory -Path $Startup -Force | Out-Null }
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

$Pythonw = Get-Pythonw
$GuardArgs = '"' + $GuardPy + '" --quiet'

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($Shortcut)
$lnk.TargetPath       = $Pythonw
$lnk.Arguments        = $GuardArgs
$lnk.WorkingDirectory = $RepoRoot
$lnk.WindowStyle      = 7
$lnk.Description      = 'LK7k: keep Google GMS disabled so Zero Touch stops factory-resetting'
$lnk.Save()
Write-Host ("[OK] 启动项已写入: " + $Shortcut)

# 立刻拉起一次，不用等下次登录。
$running = Get-GuardProcess
if ($running) {
    Write-Host ("[..] 守护已在运行 (PID " + ($running | Select-Object -First 1).ProcessId + ")，不重复拉起")
} else {
    Start-Process -FilePath $Pythonw -ArgumentList $GuardArgs -WorkingDirectory $RepoRoot -WindowStyle Hidden
    Start-Sleep -Seconds 3
    $running = Get-GuardProcess
    if ($running) {
        Write-Host ("[OK] 守护已启动 (PID " + ($running | Select-Object -First 1).ProcessId + ")")
    } else {
        Write-Host '[!] 启动后没查到进程，请检查日志' -ForegroundColor Yellow
    }
}

$log = Join-Path $LogDir 'guard.log'
if (Test-Path $log) {
    Write-Host '  最近日志:'
    Get-Content $log -Tail 6 -Encoding UTF8 | ForEach-Object { Write-Host ("    " + $_) }
}
Write-Host ''
Write-Host '完成。登录 Windows 后守护会自动在后台运行；查看状态： pwsh -File tools\install_gms_guard.ps1 -Status'
