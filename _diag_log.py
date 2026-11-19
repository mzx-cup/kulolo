import subprocess, time, os
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8); sh("input","keyevent","3"); time.sleep(1.0)
sh("settings","put","global","low_power","0")
sh("logcat","-c")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","set","level","55"); time.sleep(1.5)
sh("dumpsys","battery","set","level","8"); time.sleep(3.0)
# 抓电量卡相关日志
log = sh("logcat","-d","-b","all","-t","300")
import re
kw = re.compile(r"batterylow|battery_saver|batterysaver|lowbattery|batteryreminder|BATTERY_REMINDER|ULTRA_POWER|save_mode|PowerSaver|battery.?saver|省电|low.?power|LowBattery|SuggestionServiceCard|onCardExposed|handleReceiveIntent|filter by", re.I)
hits = [ln for ln in log.splitlines() if kw.search(ln)]
print(f"logcat 电量相关 {len(hits)} 行：")
for ln in hits[-40:]:
    print("  ", ln[:150])
sh("dumpsys","battery","reset")
