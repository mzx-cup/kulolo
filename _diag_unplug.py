import subprocess, time, os
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"; OUT=r"D:\代码\.dsh-tmp"
def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")
def shot(fn):
    for _ in range(5):
        p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
        i = p.stdout.find(b"\x89PNG\r\n\x1a\n")
        if i>=0 and len(p.stdout)>50000:
            open(fn,"wb").write(p.stdout[i:]); return fn
        time.sleep(0.6)
    return fn
import numpy as np
from PIL import Image

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8); sh("input","keyevent","3"); time.sleep(1.0)
sh("settings","put","global","low_power","0")
sh("logcat","-c")
# 伪造拔电 + 高电量 → 掉到 8
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
print("状态 after unplug+90:", [l for l in sh("dumpsys","battery").splitlines() if "level" in l or "plugged" in l or "status" in l or "AC" in l][:5])
sh("dumpsys","battery","set","level","8"); time.sleep(2.5)
fn = shot(os.path.join(OUT,"_unplug.png"))
im=Image.open(fn).convert("RGB"); a=np.asarray(im).astype(np.int32); b=a.mean(axis=2)
card=b[542:1027,639:1124]>195
print(f"卡区白占比={card.mean():.2f}  {'有卡' if card.mean()>0.5 else '无卡'}")

log = sh("logcat","-d","-b","all","-t","400")
import re
kw = re.compile(r"batterysaver|lowbattery|batteryreminder|BATTERY_REMINDER|ULTRA_POWER|save_mode|SuggestionServiceCard|onCardExposed|handleReceiveIntent|filter by|intentId=.*[Bb]atter|batterylab", re.I)
hits=[ln for ln in log.splitlines() if kw.search(ln)]
print(f"\nlogcat 卡/电量 {len(hits)} 行：")
for ln in hits[-30:]:
    print("  ",ln[:150])
sh("dumpsys","battery","reset")
