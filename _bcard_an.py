import subprocess, time, os, re
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"
OUT = r"D:\代码\.dsh-tmp"

def sh(*cmd, timeout=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*cmd], capture_output=True, timeout=timeout)
    return (p.stdout or b"").decode("utf-8","replace")

def shot():
    fn = os.path.join(OUT,"_bcard.png")
    for _ in range(4):
        p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
        data = p.stdout
        idx = data.find(b"\x89PNG\r\n\x1a\n")   # 前面可能有 [Warning] 多屏警告
        if idx >= 0 and len(data) > 50000:
            open(fn,"wb").write(data[idx:]); return fn
        time.sleep(0.6)
    open(fn,"wb").write(p.stdout)
    return fn

# 触发
sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.6); sh("input","keyevent","3"); time.sleep(0.7)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","set","level","50"); time.sleep(1.2)
sh("dumpsys","battery","set","level","8"); time.sleep(1.6)
fn = shot()
im = Image.open(fn).convert("RGB")
W,H = im.size
print("screen", im.size)

# 卡片区域（AI Suggestions 容器 611,514,1153,1102），找卡背景边界
# 采样网格看颜色分布
def px(x,y): return im.getpixel((x,y))
print("\n== 横扫 y=760（Est.time 行上方）从 x=560 到 1170，步 20 ==")
for x in range(560, 1175, 20):
    print(f"  x={x} {px(x,760)}", end="")
print()
print("\n== 竖扫 x=630（卡片左内）从 y=520 到 1110，步 20 ==")
for y in range(520, 1115, 20):
    print(f"  y={y} {px(630,y)}", end="")
print()

# 找卡背景：桌面壁纸 vs 卡。用边缘检测（相邻色差大 = 边界）
# 横扫 y=700 找左右边界
def is_card_edge(c1, c2):
    return sum(abs(a-b) for a,b in zip(c1,c2)) > 60

print("\n== 卡左右边界（y=700）==")
row = [px(x,700) for x in range(560,1175)]
edges = [560+i for i in range(1,len(row)) if is_card_edge(row[i-1],row[i])]
print("  变化点 x:", edges[:20])
print("\n== 卡上下边界（x=880）==")
col = [px(880,y) for y in range(500,1110)]
vedges = [500+i for i in range(1,len(col)) if is_card_edge(col[i-1],col[i])]
print("  变化点 y:", vedges[:20])
sh("dumpsys","battery","reset")
