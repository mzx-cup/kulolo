"""临时：双通道 ASCII（亮度 + 橙色）看现有 PNG 与候选原始帧卡面布局。"""
import os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"
RAMP = "@%#*+=-:. "

def ascii_map(arr, w=64):
    h = arr.shape[0] * w // arr.shape[1] // 2
    im = Image.fromarray(arr.astype(np.uint8)).resize((w, h), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)
    lo, hi = a.min(), a.max()
    a = (a - lo) / (hi - lo + 1e-6)
    idx = np.clip((a * (len(RAMP) - 1)).astype(int), 0, len(RAMP) - 1)
    return "\n".join("".join(RAMP[v] for v in row) for row in idx)

for tag, path in (("CURRENT battery_zh", os.path.join(CARDS, "battery_zh.png")),
                  ("_bcard v1 crop", None),
                  ("_lk7k_s2 v3 crop", None)):
    if path:
        im = Image.open(path).convert("RGBA")
        bg = Image.new("RGBA", im.size, (30, 30, 30, 255))
        rgb = np.asarray(Image.alpha_composite(bg, im).convert("RGB")).astype(np.int16)
    elif "bcard" in tag:
        rgb = np.asarray(Image.open(os.path.join(TMP, "_bcard.png")).convert("RGB").crop((639, 542, 1124, 1027))).astype(np.int16)
    else:
        rgb = np.asarray(Image.open(os.path.join(TMP, "_lk7k_batt_s2.png")).convert("RGB").crop((546, 195, 1032, 681))).astype(np.int16)
    lum = rgb.mean(axis=2)
    om = ((rgb[..., 0] > 170) & (rgb[..., 1] > 70) & (rgb[..., 1] < 190) & (rgb[..., 2] < 140)).astype(np.float32) * 255
    print(f"===== {tag} : LUMINANCE =====")
    print(ascii_map(lum))
    print(f"===== {tag} : ORANGE (# = orange) =====")
    print(ascii_map(om))
    print()
