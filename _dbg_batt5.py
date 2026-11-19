"""调试5：抓前台 buddy 卡 + base 卡，分析内容（白体/暗字/图标区），判断哪张是电量卡。"""
import subprocess, time, re, os
import numpy as np
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
OUT = r"D:\代码\.dsh-tmp"; CARD=(639,542,1124,1027)

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def shot(fn):
    p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
    i = p.stdout.find(b"\x89PNG\r\n\x1a\n")
    if i>=0: open(fn,"wb").write(p.stdout[i:])
    return fn

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

def analyze(fn, tag):
    im=Image.open(fn).convert("RGB"); a=np.asarray(im.crop(CARD))
    h,w,_=a.shape; b=a.mean(axis=2)
    white=(b>200).mean(); dark=(b<100).mean()
    # 分区：上图标/标题、中内容、下按钮
    top=a[:int(h*0.3)]; mid=a[int(h*0.3):int(h*0.7)]; bot=a[int(h*0.7):]
    def d(x): return f"{(x.mean(axis=2)<100).mean():.2f}"
    print(f"  {tag}: 白体={white:.2f} 暗字={dark:.2f} 中心={a[h//2,w//2].tolist()} 暗比(上/中/下)={d(top)}/{d(mid)}/{d(bot)}")
    # 保存裁图
    im.crop(CARD).save(os.path.join(OUT,f"_card_{tag}.png"))

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(2.5)
xml=dump()
front="buddy" if "atomic_buddy_card_root" in xml else ("base" if "atomic_base_card_root" in xml else "?")
print(f"前台卡={front}")
fn=shot(os.path.join(OUT,"_front.png")); analyze(fn, f"front_{front}")
# 打印 buddy 卡的 text/desc
for tag in re.findall(r'<node\b[^>]*>', xml):
    b=(re.search(r'bounds="([^"]*)"',tag) or [None,""])[1]
    mm=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',b)
    if not mm: continue
    x1,y1,x2,y2=map(int,mm.groups()); cx,cy=(x1+x2)//2,(y1+y2)//2
    if 630<=cx<=1130 and 540<=cy<=1030:
        t=(re.search(r'text="([^"]*)"',tag) or [None,""])[1]
        cd=(re.search(r'content-desc="([^"]*)"',tag) or [None,""])[1]
        rid=(re.search(r'resource-id="([^"]*)"',tag) or [None,""])[1]
        cls=(re.search(r'class="([^"]*)"',tag) or [None,""])[1]
        if t or cd or rid: print(f"    {rid.split('/')[-1] or '-'}[{cls.split('.')[-1]}] t={t!r} cd={cd!r}")
sh("dumpsys","battery","reset")
