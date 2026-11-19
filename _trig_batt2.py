"""临时：触发真电量卡（>10% → ≤10%），竖滑轮播找橙环电量卡并截屏取证。

判定特征（用户给的真卡图）：白底圆角卡，中央橙色圆环+手机图标，
下方「预计还可使用：X小时Y分钟」+ 橙色胶囊「省电模式」按钮。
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

# 触发：未进省电 + 电量 90 → 8
dev.shell("settings put global low_power 0")
dev.shell("dumpsys battery unplug")
dev.shell("dumpsys battery set level 90")
time.sleep(1.8)
dev.shell("dumpsys battery set level 8")
time.sleep(2.5)
print("battery level now:", dev.shell("dumpsys battery | grep level").strip().splitlines()[0])

# 竖滑轮播找电量卡：每屏截图，肉眼核验（模型能读图了）
W = 1208
cx = 882   # 智慧建议轮播容器 (611..1153) 中心 x
yb, yt = 962, 654  # (514..1102) 内部滑动
for i in range(10):
    png = dev.screenshot_png()
    im = Image.open(io.BytesIO(png))
    out = rf"{OUT_DIR}\_batt2_s{i}.png"
    im.save(out)
    print("saved", out)
    # 竖滑下一屏
    dev.shell(f"input swipe {cx} {yb} {cx} {yt} 280")
    time.sleep(1.6)

# 恢复电量
dev.shell("dumpsys battery reset")
print("battery reset done")
