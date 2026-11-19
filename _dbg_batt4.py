"""调试4：触发低电量后不滑动，每秒轮询 widget，看有哪些卡自动轮换、save_mode 何时出现。"""
import subprocess, time, re
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "4426831000001993"
WIDGET = (611, 514, 1153, 1102)

def sh(*c, t=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*c], capture_output=True, timeout=t); return (p.stdout or b"").decode("utf-8","replace")

def dump():
    sh("uiautomator","dump","/sdcard/u.xml"); return sh("cat","/sdcard/u.xml")

def rids(xml):
    s=set()
    for tag in re.findall(r'<node\b[^>]*>', xml):
        b=(re.search(r'bounds="([^"]*)"',tag) or [None,""])[1]
        mm=re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',b)
        if not mm: continue
        x1,y1,x2,y2=map(int,mm.groups()); cx,cy=(x1+x2)//2,(y1+y2)//2
        if 611<=cx<=1153 and 514<=cy<=1102:
            rid=(re.search(r'resource-id="([^"]*)"',tag) or [None,""])[1]
            if rid: s.add(rid.split('/')[-1])
    return sorted(s)

sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.8)
sh("input","keyevent","3"); time.sleep(1.2)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","reset"); time.sleep(1.0)
sh("dumpsys","battery","unplug")
sh("dumpsys","battery","set","level","90"); time.sleep(1.8)
sh("dumpsys","battery","set","level","8")
print("触发完成，开始轮询（不滑动）...")
for i in range(22):
    xml=dump(); rs=rids(xml)
    mark=" <== save_mode!" if "save_mode_button" in rs else ""
    base=" [base]" if any("base_card" in r for r in rs) else ""
    print(f"[{i:2d}s] {rs}{base}{mark}")
    if "save_mode_button" in rs: break
    time.sleep(1)
sh("dumpsys","battery","reset")
