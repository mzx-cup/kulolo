"""临时：现有 PNG 行列剖面 + 其余候选帧 MAE 匹配。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

im = Image.open(os.path.join(CARDS, "battery_zh.png")).convert("RGBA")
a = np.asarray(im).astype(np.int16)
rgb, al = a[..., :3], a[..., 3]
lum = rgb.mean(axis=2)
wm = lum > 230
om = (rgb[..., 0] > 180) & (rgb[..., 1] > 80) & (rgb[..., 1] < 190) & (rgb[..., 2] < 130)
print("== battery_zh 行剖面 (每16行) ==")
for y in range(0, 512, 16):
    row = slice(y, y + 16)
    print(f"y={y:3d} white={wm[row].mean():.2f} orange={om[row].mean():.2f} lum={lum[row].mean():5.1f} alpha={al[row].mean():.2f}")
print()
print("== 列剖面 (每32列) ==")
for x in range(0, 512, 32):
    col = slice(x, x + 32)
    print(f"x={x:3d} white={wm[:, col].mean():.2f} orange={om[:, col].mean():.2f} lum={lum[:, col].mean():5.1f}")
