"""临时：触发电量卡后 dump UI 树，逐屏搜电量卡特征 rid/文字。"""
import sys
import subprocess
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device, KEY_HOME, KEY_WAKEUP

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "4426831000001993"


def sh(cmd, timeout=15):
    return subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, timeout=timeout).stdout.decode("utf-8", "ignore").strip()


dev = Device(serial=SER)
dev.stayon(True)
dev.key(KEY_WAKEUP)
time.sleep(0.8)
dev.shell("wm dismiss-keyguard")
time.sleep(1.0)
for _ in range(3):
    if "NotificationShade" in dev.focus():
        dev.key(4)
        time.sleep(0.4)
dev.key(KEY_HOME)
time.sleep(1.2)

# 干净触发
sh(["dumpsys", "battery", "reset"])
time.sleep(1.0)
sh(["dumpsys", "battery", "unplug"])
sh(["dumpsys", "battery", "set", "status", "1"])
sh(["dumpsys", "battery", "set", "level", "90"])
time.sleep(2.0)
sh(["dumpsys", "battery", "set", "level", "8"])
time.sleep(3.0)
print("battery:", sh(["dumpsys", "battery", "|", "grep", "-E", "level:|status:"]).replace("\n", " | "))

cx, yb, yt = 882, 962, 654
feats = ["estimated_time_desc", "standby_time", "save_mode_button",
         "预计", "省电", "剩余", "可使用", "Battery", "battery", "low_battery", "battery_reminder"]
for i in range(8):
    try:
        ns = dev.dump()
    except Exception as e:
        print(f"[{i}] dump fail: {e}")
        ns = []
    hits = []
    for n in ns:
        blob = f"{n.text or ''} {n.desc or ''} {n.rid or ''}"
        if any(f in blob for f in feats):
            hits.append(f"{n.rid} t={n.text!r} d={n.desc!r} b={n.bounds} cls={n.cls}")
    print(f"[{i}] hits={len(hits)}")
    for h in hits[:15]:
        print("    ", h)
    if not hits:
        region = [n for n in ns if n.bounds and n.bounds[1] >= 500 and n.bounds[3] <= 1150 and (n.text or n.desc)]
        for n in region[:10]:
            print("    reg:", n.rid, repr(n.text or n.desc), n.bounds, n.cls)
    sh(["input", "swipe", str(cx), str(yb), str(cx), str(yt), "280"])
    time.sleep(1.6)

sh(["dumpsys", "battery", "reset"])
print("reset done")
