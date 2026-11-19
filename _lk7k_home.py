"""临时：唤醒解锁 TECNO LK7k 并截屏，看桌面/智慧建议轮播布局。"""
import io
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")
from PIL import Image

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device

dev = Device(serial="1647125633004405")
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
png = dev.screenshot_png()
im = Image.open(io.BytesIO(png))
im.save(r"D:\代码\.dsh-tmp\_lk7k_home.png")
print("screen:", im.size, "focus:", dev.focus())
print("serial:", dev.serial)

# dump 桌面节点，找智慧建议轮播
try:
    ns = dev.dump()
    for n in ns:
        blob = (n.text or "") + " " + (n.desc or "")
        if "智慧" in blob or "建议" in blob or "AI" in blob or "AI " in blob:
            print("  HIT:", n.rid, repr(n.text or n.desc), n.bounds, n.cls)
except Exception as e:
    print("dump fail:", e)
