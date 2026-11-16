"""查当前 flight_reminder TPK（serviceId 65424）是否在白名单、tpk 能否下载/安装。
grep 目标：TACS-SwitchUtils 里 flight_reminder 那行、getTpkConfigByIntentId 里 65424、
CloudTpkDownloader 的下载结果。"""
import subprocess, re, sys
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def sh(cmd, timeout=25):
    try:
        r = subprocess.run([ADB, "-s", SER, "shell"] + (cmd if isinstance(cmd, list) else ["sh", "-c", cmd]),
                           capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return r.stdout
    except Exception as e:
        return f"<err {e}>"

# 1) 当前 tpk 白名单里有没有 flight_reminder / 65424
log = sh("logcat -d -t 3000 | grep -iE 'flight_reminder|65424|flight_variflight|AITIPS_Flight|FlightService|FlightRender|FlightManager' | grep -viE 'ThermalEngine|StaticManager' | tail -40")
print("=== flight 相关最近日志 ===")
print(log or "(空)")

# 2) 看 tpk 侧配置：prebuild 有没有 flight 相关 tpk
print("=== brain 里 flight tpk 线索（dumpsys / pm） ===")
print(sh("pm list packages | grep -iE 'tpk|flight|umetrip|variflight'"))

# 3) CloudTpkDownloader 最近结果
print("=== TPK 下载日志 ===")
print(sh("logcat -d -t 2000 | grep -iE 'CloudTpkDownloader|downloadTpk|tpkPackageList|getTpkConfigByIntentId' | tail -20"))
