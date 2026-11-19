"""调试：触发低电量后，滑 AI Suggestions 轮播，打印每步 widget 区域的 text/rid，看卡怎么轮换。"""
import subprocess, time
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
WIDGET = (611, 514, 1153, 1102)

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

def widget_items(xml):
    import re
    out=[]
    for m in re.finditer(r'<node[^>]*?text="([^"]*)"[^>]*?resource-id="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml):
        t,rid,x1,y1,x2,y2=m.group(1),m.group(2),int(m.group(3)),int(m.group(4)),int(m.group(5)),int(m.group(6))
        cx,cy=(x1+x2)//2,(y1+y2)//2
        if 611<=cx<=1153 and 514<=cy<=1102 and (t or rid):
            out.append(f"{rid.split('/')[-1] if rid else 'noRid'}={t!r}")
    return out

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8"); time.sleep(2.2)
cx=(WIDGET[0]+WIDGET[2])//2; yb=WIDGET[3]-140; yt=WIDGET[1]+140
for i in range(8):
    xml=dump(); items=widget_items(xml)
    print(f"[{i}] {items}")
    sh("input","swipe",str(cx),str(yb),str(cx),str(yt),"280")
    time.sleep(1.6)
sh("dumpsys","battery","reset")
