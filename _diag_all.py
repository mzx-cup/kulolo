import subprocess, time
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
def sh(*c, t=20):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")
sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8); sh("input","keyevent","3"); time.sleep(1.0)
sh("settings","put","global","low_power","0")
sh("logcat","-c")
sh("dumpsys","battery","reset"); time.sleep(1.5)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(2.0)
sh("dumpsys","battery","set","level","8"); time.sleep(3.5)
log = sh("logcat","-d","-b","all","-t","2000")
sh("dumpsys","battery","reset")
lines = log.splitlines()
print(f"总日志 {len(lines)} 行，找电量/卡/建议相关：")
import re
# 宽匹配
kw = re.compile(r"level[:=]\s*8\b|LowBattery|low_battery|BatterySaver|battery_saver|SaverMode|PowerSave|save.?mode|Suggestion|island|Island|smart.?island|charge|Charg|battery|Batt", re.I)
seen=set()
for ln in lines:
    if kw.search(ln) and ln not in seen:
        seen.add(ln)
        # 去掉时间戳列，打印 tag+msg
        print("  ", ln[:160])
