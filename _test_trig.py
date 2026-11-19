import subprocess, time, os, sys
import numpy as np
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"; OUT = r"D:\代码\.dsh-tmp"
sys.path.insert(0, r"D:\代码\phone-remote")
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

# 切回 en-US
from phone_ctl import Device
import locale_switch
dev = Device(serial=SER)
print("切回 en-US...")
locale_switch.ensure_locale(dev, "en-US", timeout=300)
print("  now:", locale_switch.read_locale(dev))
time.sleep(3)

# 连测 3 次：reset→55→8，看卡是否出现
sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8); sh("input","keyevent","3"); time.sleep(1.2)
for k in range(3):
    sh("dumpsys","battery","reset"); time.sleep(1.0)
    sh("settings","put","global","low_power","0")
    sh("dumpsys","battery","set","level","55"); time.sleep(1.5)
    sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
    fn = shot(os.path.join(OUT,f"_test_{k}.png"))
    im = Image.open(fn).convert("RGB"); a=np.asarray(im).astype(np.int32); b=a.mean(axis=2)
    card = b[542:1027, 639:1124] > 195   # 固定卡区白占比
    print(f"  [{k}] 卡区白占比={card.mean():.2f}  {'有卡' if card.mean()>0.5 else '无卡'}")
    sh("dumpsys","battery","reset")
