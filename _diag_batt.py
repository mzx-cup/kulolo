import subprocess, time, os
import numpy as np
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"; OUT = r"D:\代码\.dsh-tmp"
def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")
def shot():
    for _ in range(5):
        p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
        i = p.stdout.find(b"\x89PNG\r\n\x1a\n")
        if i>=0 and len(p.stdout)>50000:
            fn=os.path.join(OUT,"_diag.png"); open(fn,"wb").write(p.stdout[i:]); return fn
        time.sleep(0.6)
    return os.path.join(OUT,"_diag.png")

print("locale:", sh("getprop","persist.sys.locale").strip())
sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8); sh("input","keyevent","3"); time.sleep(1.5)
print("focus:", sh("dumpsys","window").split("mCurrentFocus")[1].split("\n")[0].strip() if "mCurrentFocus" in sh("dumpsys","window") else "?")
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","set","level","55"); time.sleep(1.5)
sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
im = Image.open(shot()).convert("RGB"); a=np.asarray(im).astype(np.int32); bright=a.mean(axis=2); H,W=bright.shape
# 白卡区行/列密度（全宽，处理 RTL）
white = bright>195
# 分块密度：把屏分成 8x12 网格，标出白密度高的格
gy, gx = 12, 8
print("白密度网格（行=纵向12，列=横向8）：")
for r in range(gy):
    row=""
    for c in range(gx):
        blk = white[r*H//gy:(r+1)*H//gy, c*W//gx:(c+1)*W//gx]
        d = blk.mean()
        row += " .:*#"[min(4,int(d*5))]
    print(f"  y{r*H//gy:4d} |{row}|")
sh("dumpsys","battery","reset")
