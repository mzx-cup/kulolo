"""找到智慧建议小部件（AI Suggestions），翻页找接驳卡，截图+抓文案。"""
import sys, time, subprocess, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"
dev = Device(serial=SER)

def dump():
    subprocess.run([ADB,"-s",SER,"shell","uiautomator","dump","/sdcard/ui.xml"], capture_output=True, timeout=20)
    return subprocess.run([ADB,"-s",SER,"shell","cat","/sdcard/ui.xml"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20).stdout

def texts(x):
    return [m.Groups[1].Value for m in re.finditer(r'text="([^"]+)"', x) if m.Groups[1].Value.strip()]

# 先看当前屏
x = dump(); t = texts(x)
print("当前屏:", t[:30])

# 找 AI Suggestions / 智慧建议 节点 bounds
for m in re.finditer(r'<node[^>]*text="(AI Suggestions|智慧建议|接驳|打车|公交)[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x):
    print("  node:", m.group(1), m.group(2), m.group(3))

# 尝试：左滑到负一屏（智慧建议常在最左屏）+ 上滑找小部件
for swipe in [(-900,1180,-200,1180), (-200,1180,-900,1180)]:
    dev.swipe(swipe[0],swipe[1],swipe[2],swipe[3],400); time.sleep(1.2)
    x = dump(); t = texts(x)
    joined = " | ".join(t[:35])
    print("swipe", swipe, "->", joined[:200])
    hit = [w for w in ["接驳","打车","公交","地铁","换乘","G3357","重庆","成都","出行"] if w in joined]
    if hit:
        print("  *** 命中关键词:", hit)
        subprocess.run([ADB,"-s",SER,"exec-out","screencap","-p"], capture_output=True)
        subprocess.run(["cmd","/c",f'"{ADB}" -s {SER} exec-out screencap -p > D:\\代码\\phone-remote\\_tmp_transfer_hit.png'], capture_output=True)
        print("  截图: _tmp_transfer_hit.png")
        break
