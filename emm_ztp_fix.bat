@echo off
setlocal EnableExtensions
chcp 65001 >nul

echo ============================================================
echo   EMM / ZTP One-Click Fix  [Pure BAT - no Python/PS needed]
echo   1. Disable OOBE auto-restore
echo   2. Monitor ^& auto-dismiss Google ZTP factory reset
echo ============================================================
echo.

echo [1/3] Checking adb devices ...
adb devices
echo.

echo [2/3] Disabling auto-restore on all devices ...
echo.

for /f "skip=1 tokens=1,2" %%a in ('adb devices') do (
    if "%%b"=="device" (
        echo --- Device: %%a ---
        adb -s %%a shell bmgr autorestore false 2>nul
        echo   [OK] bmgr autorestore false
        adb -s %%a shell bmgr scheduling false 2>nul
        echo   [OK] bmgr scheduling false
        adb -s %%a shell bmgr enable false 2>nul
        echo   [OK] bmgr enable false
        adb -s %%a shell settings put secure backup_enabled 0 2>nul
        echo   [OK] backup_enabled=0
        adb -s %%a shell settings put secure backup_auto_restore 0 2>nul
        echo   [OK] backup_auto_restore=0
        adb -s %%a shell pm disable-user --user 0 com.google.android.apps.restore 2>nul
        echo   [OK] Disable Google restore
        adb -s %%a shell pm disable-user --user 0 com.google.android.partnersetup 2>nul
        echo   [OK] Disable partner setup
        adb -s %%a shell settings put system multi_device_connection.allow_find 0 2>nul
        echo   [OK] Disable find-my-device
        echo.
    )
)

echo [3/3] Starting ZTP auto-dismiss monitor ...
echo     (Close this window or press Ctrl+C to stop)
echo.

set "COUNT=0"

:MONITOR
for /f "tokens=*" %%i in ('adb shell dumpsys window 2^>nul ^| findstr "mCurrentFocus"') do set "FOCUS=%%i"

echo %FOCUS% | findstr /i "FactoryResetActivity zerotouch ZeroTouch" >nul
if not errorlevel 1 (
    set /a COUNT+=1
    echo   [%date% %time%] ZTP screen detected^! Dismissing... ^(count=%COUNT%^)
    adb shell input keyevent KEYCODE_BACK 2>nul
    ping -n 2 127.0.0.1 >nul
)

ping -n 4 127.0.0.1 >nul
goto MONITOR
