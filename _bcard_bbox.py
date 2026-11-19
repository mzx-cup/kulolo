import subprocess, time, os
import numpy as np
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"; OUT = r"D:\代码\.dsh-tmp"

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def shot():
    for _ in range(4):
        p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
        i = p.stdout.find(b"\x89PNG\r\n\x1a\n")
        if i>=0 and len(p.stdout)>50000:
            fn=os.path.join(OUT,"_bcard.png"); open(fn,"wb").write(p.stdout[i:]); return fn
        time.sleep(0.6)
    return os.path.join(OUT,"_bcard.png")

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.6); sh("input","keyevent","3"); time.sleep(0.7)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","set","level","50"); time.sleep(1.2)
sh("dumpsys","battery","set","level","8"); time.sleep(1.6)
im = Image.open(shot()).convert("RGB")
a = np.asarray(im).astype(np.int32)
bright = a.mean(axis=2)
H,W = bright.shape

# 限定卡区 x[620,1165] y[450,1110]（隔离右侧 AI Suggestions 卡，避开时钟）
sub = bright[450:1110, 620:1165]
white = sub > 195
# 行密度：每行白像素占比
rowden = white.mean(axis=1)
colden = white.mean(axis=0)
rows = [i+450 for i,d in enumerate(rowden) if d>0.25]     # 白占>25% 的行 = 卡体
cols = [i+620 for i,d in enumerate(colden) if d>0.25]
if rows and cols:
    T,B = min(rows), max(rows); L,R = min(cols), max(cols)
    print(f"卡体 bbox（白密度）: x[{L},{R}] y[{T},{B}]  w={R-L+1} h={B-T+1}")

    # 圆角半径：顶边 T 行处白起始离 L 的水平偏移
    rad=0
    for y in range(T, min(T+140, B)):
        x=L
        while x<R and bright[y,x]<195: x+=1
        rad=max(rad, x-L)
    print(f"圆角半径估计: {rad}px")

    # 卡背景色采样（左上内侧）
    print("卡背景采样:", im.getpixel((L+20,(T+B)//2)), im.getpixel(((L+R)//2, T+15)), im.getpixel((R-20,(T+B)//2)))
else:
    print("未找到卡体", len(rows), len(cols))

sh("dumpsys","battery","reset")
