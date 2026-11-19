"""临时：LK7k 触发电量卡后，dump UI 树 + 抓 logcat 派发证据（不依赖读图）。"""
import subprocess
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device, KEY_HOME, KEY_WAKEUP

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "1647125633004405"


def sh(cmd, timeout=15):
    return subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, timeout=timeout).stdout.decode("utf-8", "ignore").strip()


def logcat(pat):
    out = subprocess.run([ADB, "-s", SER, "logcat", "-d", "-b", "all"], capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
    return [l for l in out.splitlines() if pat in l]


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
subprocess.run([ADB, "-s", SER, "logcat", "-c"], capture_output=True)
sh(["dumpsys", "battery", "reset"])
time.sleep(1.0)
sh(["dumpsys", "battery", "unplug"])
sh(["dumpsys", "battery", "set", "status", "1"])
sh(["dumpsys", "battery", "set", "level", "90"])
time.sleep(2.0)
sh(["dumpsys", "battery", "set", "level", "8"])
time.sleep(3.0)

# 派发证据
for p in ["syncBatteryReminder", "BATTERY_REMINDER", "battery_reminder", "BatteryDataProvider"]:
    lines = logcat(p)
    print(f"{p}: {len(lines)}")
    for l in lines[-4:]:
        print("   ", l[:180])

print("=== 轮播 dump ===")
cx, yb, yt = 789, 640, 300
for i in range(6):
    try:
        ns = dev.dump()
    except Exception as e:
        print(f"[{i}] dump fail: {e}")
        ns = []
    # 智慧建议容器区域 (546,195,1032,721)
    region = [n for n in ns if n.bounds and n.bounds[1] >= 190 and n.bounds[3] <= 730 and (n.text or n.desc)]
    print(f"[{i}]")
    for n in region[:12]:
        print("    ", n.rid, repr(n.text or n.desc), n.bounds, n.cls)
    sh(["input", "swipe", str(cx), str(yb), str(cx), str(yt), "280"])
    time.sleep(1.6)

sh(["dumpsys", "battery", "reset"])
print("reset done")
