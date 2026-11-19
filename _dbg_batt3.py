"""调试3：滑到 base_card 时截图 + 打印卡区原始 XML 文本节点 + 白体校验，确认是否电量卡。"""
import subprocess, time, re, os
import numpy as np
from PIL import Image
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
WIDGET = (611, 514, 1153, 1102); OUT = r"D:\代码\.dsh-tmp"

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def shot(fn):
    p = subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True, timeout=15)
    i = p.stdout.find(b"\x89PNG\r\n\x1a\n")
    if i>=0 and len(p.stdout)>50000: open(fn,"wb").write(p.stdout[i:])
    return fn

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
cx=(WIDGET[0]+WIDGET[2])//2; yb=WIDGET[3]-140; yt=WIDGET[1]+140
got=False
for i in range(12):
    xml=dump()
    if "atomic_base_card_root" in xml and "atomic_base_card_action_button" in xml:
        print(f"[{i}] base_card 就位，抓取")
        # 打印卡区所有 text 节点（含空）
        for tag in re.findall(r'<node\b[^>]*>', xml):
            b=(re.search(r'bounds="([^"]*)"',tag) or [None,""])[1]
            mm=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',b)
            if not mm: continue
            x1,y1,x2,y2=map(int,mm.groups()); cxx,cyy=(x1+x2)//2,(y1+y2)//2
            if 630<=cxx<=1130 and 540<=cyy<=1030:
                t=(re.search(r'text="([^"]*)"',tag) or [None,"?"])[1]
                cd=(re.search(r'content-desc="([^"]*)"',tag) or [None,""])[1]
                rid=(re.search(r'resource-id="([^"]*)"',tag) or [None,""])[1]
                cls=(re.search(r'class="([^"]*)"',tag) or [None,""])[1]
                if t or cd or rid: print(f"    {rid.split('/')[-1] or '-'}[{cls.split('.')[-1]}] t={t!r} cd={cd!r}")
        fn=shot(os.path.join(OUT,"_base_card.png"))
        im=Image.open(fn).convert("RGB")
        a=np.asarray(im.crop((639,542,1124,1027)))
        white=((a.mean(axis=2)>200)).mean()
        ctr=a[243,243].tolist(); title=a[60,150:340].mean(axis=0).astype(int).tolist()
        print(f"    白体占比={white:.2f} 中心={ctr} 标题区均色={title}")
        got=True; break
    sh("input","swipe",str(cx),str(yb),str(cx),str(yt),"280")
    time.sleep(1.6)
if not got: print("12 次内没等到 base_card")
sh("dumpsys","battery","reset")
