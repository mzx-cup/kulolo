"""调试6：触发后查 launcher/TACS 日志，看电量卡 show/expose/频控/过滤原因。"""
import subprocess, time
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("logcat","-c")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(6)
log=sh("logcat","-d","-b","all")
sh("dumpsys","battery","reset")
kw=["BATTERY_REMINDER","onShow","onCardExposed","onHide","SuggestionServiceCard","RuleFrequency","showCount","getMaxExist","ExposureTracker","availableService","buddy in entry","isShown","frequency","Freq"]
lines=[l for l in log.splitlines() if any(k in l for k in kw)]
print(f"总命中 {len(lines)} 行:")
for l in lines[-40:]:
    print("  "+l[:175])
