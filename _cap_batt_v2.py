"""临时：在 TECNO LK7k 上采电量卡三语图（文字模式，rid save_mode_button 判定）。

触发：非省电 + 非充电(status=1) + 电量 90→8。
轮播：智慧建议容器 (546,195,1032,721)，竖滑找 save_mode_button rid。
"""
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


def sh(cmd, timeout=15):
    return subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, timeout=timeout).stdout.decode("utf-8", "ignore").strip()


def shot():
    p = subprocess.run([ADB, "-s", SER, "exec-out", "screencap", "-p"], capture_output=True, timeout=30)
    data = p.stdout
    idx = data.find(b"\x89PNG\r\n\x1a\n")
    return Image.open(io.BytesIO(data[idx:]))


def rounded_mask(size, radius, ss=4):
    """超采样圆角遮罩，返回 0..1 float 数组，size=边长。"""
    S = size * ss
    r = radius * ss
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = np.minimum(xx, S - 1 - xx)
    dy = np.minimum(yy, S - 1 - yy)
    d = np.sqrt(np.maximum(r - dx, 0) ** 2 + np.maximum(r - dy, 0) ** 2)
    m = np.clip(r - d, 0, 1)  # 圆角内=1，角外按距离衰减
    m = m.reshape(size, ss, size, ss).mean(axis=(1, 3))
    return m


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


def find_and_grab(lang):
    """轮播找 save_mode_button，命中截图裁卡。返回保存路径或 None。"""
    cx, yb, yt = 789, 640, 300
    for i in range(12):
        try:
            ns = dev.dump()
        except Exception:
            ns = []
        hit = [n for n in ns if (n.rid or "").split("/")[-1] in CARD_RIDS]
        if hit:
            im = shot()
            # 用 save_mode_button/standby_time 的 bounds 推算卡面 bbox
            sb = [n for n in hit if (n.rid or "").endswith("save_mode_button")]
            if not sb:
                sb = hit
            b = sb[0].bounds  # (l,t,r,b)
            # 卡面比按钮宽：文字 x 范围约 (614,964)，卡面左右各扩 ~50px，上下扩
            pad = 60
            box = (max(0, 614 - pad), max(0, b[1] - 200), min(im.width, 964 + pad), min(im.height, b[3] + 60))
            crop = im.crop(box)
            # 白密度检测紧 bbox
            arr = np.asarray(crop.convert("RGB"), dtype=np.int16)
            white = (arr[:, :, 0] > 230) & (arr[:, :, 1] > 230) & (arr[:, :, 2] > 230)
            rows = white.sum(axis=1)
            cols = white.sum(axis=0)
            ys = np.where(rows > crop.width * 0.2)[0]
            xs = np.where(cols > crop.height * 0.2)[0]
            if len(xs) and len(ys):
                box2 = (box[0] + xs[0], box[1] + ys[0], box[0] + xs[-1], box[1] + ys[-1])
            else:
                box2 = box
            crop2 = im.crop(box2)
            w, h = crop2.size
            side = max(w, h)
            # 方形填充到 side
            sq = Image.new("RGBA", (side, side), (255, 255, 255, 0))
            sq.paste(crop2, ((side - w) // 2, (side - h) // 2))
            sq = sq.resize((512, 512), Image.LANCZOS)
            # 圆角
            rad = 70
            mask = rounded_mask(512, rad)
            a = np.asarray(sq).astype(np.int16)
            a[..., 3] = np.minimum(a[..., 3], (mask * 255).astype(np.int16))
            out = Image.fromarray(a.astype(np.uint8), "RGBA")
            path = rf"D:\代码\phone-remote\web-src\public\cards\battery_{lang}.png"
            out.save(path)
            print(f"[{lang}] saved {path} box={box2} white_ratio={white.mean():.3f}")
            return path
        sh(["input", "swipe", str(cx), str(yb), str(cx), str(yt), "280"])
        time.sleep(1.6)
    return None


if __name__ == "__main__":
    lang = sys.argv[1] if len(sys.argv) > 1 else "zh"
    trigger()
    p = find_and_grab(lang)
    print("RESULT:", p)
    sh(["dumpsys", "battery", "reset"])
