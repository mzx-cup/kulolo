"""调试2：滑到 base_card 时，健壮解析 widget 内每个节点的 text/rid/class/bounds，确认是否电量卡。"""
import subprocess, time, re
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
WIDGET = (611, 514, 1153, 1102)

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

def nodes(xml):
    out=[]
    for tag in re.findall(r'<node\b[^>]*>', xml):
        g=lambda k: (re.search(k+r'="([^"]*)"', tag) or [None,""])[1] if re.search(k+r'="([^"]*)"', tag) else ""
        t=g("text"); rid=g("resource-id"); cls=g("class"); b=g("bounds")
        mm=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', b)
        if not mm: continue
        x1,y1,x2,y2=map(int,mm.groups()); cx,cy=(x1+x2)//2,(y1+y2)//2
        if 611<=cx<=1153 and 514<=cy<=1102 and (t or rid):
            out.append(f"{rid.split('/')[-1] or 'noRid'}[{cls.split('.')[-1]}]={t!r}")
    return out

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
cx=(WIDGET[0]+WIDGET[2])//2; yb=WIDGET[3]-140; yt=WIDGET[1]+140
for i in range(10):
    xml=dump(); items=nodes(xml)
    has_base = any("atomic_base_card_root" in x for x in items)
    print(f"[{i}]{' base' if has_base else '     '} {items}")
    sh("input","swipe",str(cx),str(yb),str(cx),str(yt),"280")
    time.sleep(1.6)
sh("dumpsys","battery","reset")
