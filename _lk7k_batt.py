"""临时：在 TECNO LK7k 上触发电量卡并轮播取证。

设备：1647125633004405，1080x2364，country=CN，locale=zh-Hans-CN。
智慧建议轮播容器 (546,195,1032,721)。
"""
import io
import subprocess
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")
from PIL import Image

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "1647125633004405"
OUT = r"D:\代码\.dsh-tmp"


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

# 干净触发：非省电 + 非充电 + 90 -> 8
sh(["settings", "put", "global", "low_power", "0"])
sh(["dumpsys", "battery", "unplug"])
sh(["dumpsys", "battery", "set", "status", "1"])
sh(["dumpsys", "battery", "set", "level", "90"])
time.sleep(2.0)
sh(["dumpsys", "battery", "set", "level", "8"])
time.sleep(3.0)
print("battery:", sh(["dumpsys", "battery", "|", "grep", "-E", "level:|status:"]).replace("\n", " | "))

# 轮播：容器 (546,195,1032,721)，中心 x=789，滑动 y 620->300
cx, yb, yt = 789, 640, 300
for i in range(10):
    png = dev.screenshot_png()
    im = Image.open(io.BytesIO(png))
    im.save(rf"{OUT}\_lk7k_batt_s{i}.png")
    print("saved", i)
    sh(["input", "swipe", str(cx), str(yb), str(cx), str(yt), "280"])
    time.sleep(1.6)

sh(["dumpsys", "battery", "reset"])
print("reset done")
