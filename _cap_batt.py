"""电量卡采集 v3：触发低电量 → 滑轮播到白色 base 卡（电量卡）→ 裁切+圆角遮罩。
电量卡以图像模式渲染，用白体判定 + atomic_base_card_root 定位。用法: python _cap_batt.py <lang> [--nosw]"""
import subprocess, time, os, sys, re
import numpy as np
from PIL import Image, ImageDraw
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"; OUT = r"D:\代码\.dsh-tmp"
FIXED = (639, 542, 1124, 1027)
WIDGET = (611, 514, 1153, 1102)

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

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

def rounded_mask(size, radius, ss=4):
    m = Image.new("L",(size*ss,size*ss),0); ImageDraw.Draw(m).rounded_rectangle([0,0,size*ss-1,size*ss-1],radius=radius*ss,fill=255)
    return m.resize((size,size), Image.LANCZOS)

def set_locale(lang):
    loc={"zh":"zh-Hans-CN","en":"en-US","ar":"ar-SA"}.get(lang,"en-US")
    sys.path.insert(0,r"D:\代码\phone-remote")
    from phone_ctl import Device
    import locale_switch
    dev=Device(serial=SER); cur=str(locale_switch.read_locale(dev))
    if loc in cur: print(f"locale 已是 {loc}"); return
    print(f"切 locale {cur}->{loc} ..."); locale_switch.ensure_locale(dev,loc,timeout=300); time.sleep(3)

def white_ratio(im, box):
    a=np.asarray(im.crop(box).convert("RGB")).astype(np.int32)
    return (a.mean(axis=2)>200).mean()

def main():
    lang=sys.argv[1] if len(sys.argv)>1 else "en"
    if "--nosw" not in sys.argv: set_locale(lang)
    sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
    sh("input","keyevent","3"); time.sleep(1.2)
    sh("settings","put","global","low_power","0")
    sh("dumpsys","battery","reset"); time.sleep(1.0)
    sh("dumpsys","battery","unplug")
    sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
    sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
    cx=(WIDGET[0]+WIDGET[2])//2; yb=WIDGET[3]-140; yt=WIDGET[1]+140
    best=None
    for i in range(12):
        xml=dump()
        if "atomic_base_card_root" in xml:
            fn=shot(os.path.join(OUT,"_try.png")); im=Image.open(fn).convert("RGB")
            wr=white_ratio(im, FIXED)
            print(f"  [{i}] base_card 白体={wr:.2f}")
            if wr>0.7:
                best=im; print(f"    白卡命中"); break
        sh("input","swipe",str(cx),str(yb),str(cx),str(yt),"280")
        time.sleep(1.6)
    if best is None:
        fn=shot(os.path.join(OUT,"_try.png")); best=Image.open(fn).convert("RGB")
        print(f"  兜底用末帧 白体={white_ratio(best,FIXED):.2f}")
    L,T,R,B=FIXED; w=R-L+1
    card=best.crop((L,T,R+1,B+1)).convert("RGBA").resize((512,512), Image.LANCZOS)
    rad=int(round(72*512/w))
    base=np.asarray(card.convert("RGB")).copy(); ma=np.asarray(rounded_mask(512,rad))
    rgba=np.dstack([base, np.minimum(np.asarray(card)[:,:,3], ma)])
    op=os.path.join(CARDS,f"battery_{lang}.png")
    Image.fromarray(rgba,"RGBA").save(op)
    chk=np.asarray(Image.open(op).convert("RGBA")).astype(np.int32)
    white=((chk[:,:,:3].mean(axis=2)>200)&(chk[:,:,3]>200)).sum()
    print(f"saved {op} {os.path.getsize(op)}B rad={rad} 白体={white} {'OK' if white>100000 else '偏暗/非卡'}")
    sh("dumpsys","battery","reset")

if __name__=="__main__":
    main()
