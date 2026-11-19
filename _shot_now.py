"""临时：点亮解锁后截屏。"""
import io
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")
from PIL import Image

from phone_ctl import KEY_WAKEUP, Device

dev = Device(serial="4426831000001993")
dev.stayon(True)
dev.key(KEY_WAKEUP)
time.sleep(0.8)
dev.shell("wm dismiss-keyguard")
time.sleep(1.0)
for _ in range(3):
    f = dev.focus()
    if "NotificationShade" in f:
        dev.key(4)  # BACK
        time.sleep(0.4)
dev.key(3)  # HOME
time.sleep(1.2)
png = dev.screenshot_png()
im = Image.open(io.BytesIO(png))
im.save(r"D:\代码\.dsh-tmp\_now_screen.png")
print("screen:", im.size, "focus:", dev.focus())
