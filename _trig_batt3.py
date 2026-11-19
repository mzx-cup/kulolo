"""临时：触发真电量卡（status=1 非充电 + level 90→8），竖滑轮播找卡截屏。

用户指示（m05952）：修改到低电量时，需要 adb shell dumpsys battery set status 1
让电池处在非充电状态，才能出卡。
"""
import io
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")
from PIL import Image

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device

OUT_DIR = r"D:\代码\.dsh-tmp"

dev = Device(serial="4426831000001993")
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

# 触发：非充电 + 未进省电 + 电量 90 → 8
dev.shell("settings put global low_power 0")
dev.shell("dumpsys battery unplug")
dev.shell("dumpsys battery set status 1")     # 1 = DISCHARGING 非充电
dev.shell("dumpsys battery set level 90")
time.sleep(1.8)
dev.shell("dumpsys battery set level 8")
time.sleep(2.5)
info = dev.shell("dumpsys battery | grep -E 'level|status'").strip()
print("battery now:", info.replace("\n", " | "))

W = 1208
cx = 882
yb, yt = 962, 654
for i in range(10):
    png = dev.screenshot_png()
    im = Image.open(io.BytesIO(png))
    out = rf"{OUT_DIR}\_batt3_s{i}.png"
    im.save(out)
    print("saved", out)
    dev.shell(f"input swipe {cx} {yb} {cx} {yt} 280")
    time.sleep(1.6)

dev.shell("dumpsys battery reset")
print("battery reset done")
