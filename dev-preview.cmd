@echo off
setlocal
where pwsh.exe >nul 2>nul
if errorlevel 1 (
  powershell.exe -NoProfile -File "%~dp0desktop\run.ps1" -Dev
) else (
  pwsh.exe -NoProfile -File "%~dp0desktop\run.ps1" -Dev
)
if errorlevel 1 pause
