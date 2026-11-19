"""临时：在 TECNO LK7k 采电量卡三语图（固定方形 bbox 486x486）。"""
import io
import subprocess
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")
import numpy as np
from PIL import Image

from phone_ctl import Device, KEY_HOME, KEY_WAKEUP

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "1647125633004405"
CARD_RIDS = ("save_mode_button", "standby_time", "estimated_time_desc")
# 容器 dd5=(546,195,1032,721)，卡面方形=去掉底部标题 y195~681，即 486x486
CARD_BOX = (546, 195, 1032, 681)


def sh(cmd, timeout=15):
    return subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, timeout=15).stdout.decode("utf-8", "ignore").strip()


def shot():
    p = subprocess.run([ADB, "-s", SER, "exec-out", "screencap", "-p"], capture_output=True, timeout=30)
    data = p.stdout
    idx = data.find(b"\x89PNG\r\n\x1a\n")
    return Image.open(io.BytesIO(data[idx:]))


def rounded_mask(size, radius, ss=4):
    S = size * ss
    r = radius * ss
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = np.minimum(xx, S - 1 - xx)
    dy = np.minimum(yy, S - 1 - yy)
    d = np.sqrt(np.maximum(r - dx, 0) ** 2 + np.maximum(r - dy, 0) ** 2)
    m = np.clip(r - d, 0, 1)
    return m.reshape(size, ss, size, ss).mean(axis=(1, 3))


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


def trigger():
    sh(["settings", "put", "global", "low_power", "0"])
    sh(["dumpsys", "battery", "unplug"])
    sh(["dumpsys", "battery", "set", "status", "1"])
    sh(["dumpsys", "battery", "set", "level", "90"])
    time.sleep(2.0)
    sh(["dumpsys", "battery", "set", "level", "8"])
    time.sleep(3.0)


def grab(lang):
    cx, yb, yt = 789, 640, 300
    for i in range(12):
        try:
            ns = dev.dump()
        except Exception:
            ns = []
        hit = [n for n in ns if (n.rid or "").split("/")[-1] in CARD_RIDS]
        if hit:
            im = shot()
            crop = im.crop(CARD_BOX)  # 486x486
            # 放大 512 + 圆角 rad=72（486 卡圆角 R≈72）
            sq = crop.resize((512, 512), Image.LANCZOS)
            arr = np.asarray(sq.convert("RGBA")).astype(np.int16)
            mask = rounded_mask(512, 72)
            arr[..., 3] = np.minimum(arr[..., 3], (mask * 255).astype(np.int16))
            out = Image.fromarray(arr.astype(np.uint8), "RGBA")
            path = rf"D:\代码\phone-remote\web-src\public\cards\battery_{lang}.png"
            out.save(path)
            print(f"[{lang}] saved {path} box={CARD_BOX}")
            return path
        sh(["input", "swipe", str(cx), str(yb), str(cx), str(yt), "280"])
        time.sleep(1.6)
    return None


if __name__ == "__main__":
    lang = sys.argv[1] if len(sys.argv) > 1 else "zh"
    trigger()
    p = grab(lang)
    print("RESULT:", p)
    sh(["dumpsys", "battery", "reset"])
