import subprocess, time, re
import xml.etree.ElementTree as ET
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"

def sh(*cmd, timeout=15):
    p = subprocess.run([ADB,"-s",SER,"shell",*cmd], capture_output=True, timeout=timeout)
    return (p.stdout or b"").decode("utf-8","replace")

def bounds(s):
    m = re.search(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', s or "")
    return (int(m.group(1)),int(m.group(2)),int(m.group(3)),int(m.group(4))) if m else None

# 触发
sh("input","keyevent","224"); time.sleep(0.5); sh("wm","dismiss-keyguard"); time.sleep(0.6); sh("input","keyevent","3"); time.sleep(0.7)
sh("settings","put","global","low_power","0")
sh("dumpsys","battery","set","level","50"); time.sleep(1.2)
sh("dumpsys","battery","set","level","8"); time.sleep(1.5)
sh("uiautomator","dump","/sdcard/u.xml")
xml = sh("cat","/sdcard/u.xml")

root = ET.fromstring(xml)

def walk(node, depth, path):
    t = node.get("text",""); d = node.get("content-desc",""); b = bounds(node.get("bounds",""))
    rid = node.get("resource-id",""); cls = node.get("class","")
    lab = (t or d)
    mark = ""
    if re.search(r"battery|saver|est\.|remaining|24 h|省电|电量", lab, re.I):
        mark = "  <<<< BATTERY"
    line = "  "*depth + f"[{b}] '{lab}' rid={rid.split('/')[-1] if rid else ''} cls={cls.split('.')[-1] if cls else ''}{mark}"
    if lab or mark or depth < 2:
        print(line)
    for ch in node:
        walk(ch, depth+1, path)

walk(root, 0, [])

sh("dumpsys","battery","reset")
