"""调试7：触发后全屏 dump，搜电量卡 rid/文字任意位置，定位它渲染在哪。"""
import subprocess, time, re
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(4)
xml=dump()
sh("dumpsys","battery","reset")
print(f"dump 长度={len(xml)}")
KEYS=("save_mode","standby_time","estimated_time","battery","Battery","电量","省电","Buddy","buddy","robot","Robot","module","Suggestion")
for tag in re.findall(r'<node\b[^>]*>', xml):
    b=(re.search(r'bounds="([^"]*)"',tag) or [None,""])[1]
    mm=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',b)
    if not mm: continue
    t=(re.search(r'text="([^"]*)"',tag) or [None,""])[1]
    cd=(re.search(r'content-desc="([^"]*)"',tag) or [None,""])[1]
    rid=(re.search(r'resource-id="([^"]*)"',tag) or [None,""])[1]
    cls=(re.search(r'class="([^"]*)"',tag) or [None,""])[1]
    blob=f"{rid}|{t}|{cd}"
    if any(k in blob for k in KEYS):
        print(f"  {b} {rid.split('/')[-1] or '-'}[{cls.split('.')[-1]}] t={t!r} cd={cd!r}")
