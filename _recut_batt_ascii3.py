"""临时：更多候选帧的双通道 ASCII + 尺寸。"""
import os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
RAMP = "@%#*+=-:. "

def ascii_map(arr, w=64):
    h = arr.shape[0] * w // arr.shape[1] // 2
    im = Image.fromarray(arr.astype(np.uint8)).resize((w, h), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)
    lo, hi = a.min(), a.max()
    a = (a - lo) / (hi - lo + 1e-6)
    idx = np.clip((a * (len(RAMP) - 1)).astype(int), 0, len(RAMP) - 1)
    return "\n".join("".join(RAMP[v] for v in row) for row in idx)

jobs = [
    ("_batt2_s3 v1crop", "_batt2_s3.png", (639, 542, 1124, 1027)),
    ("_batt3_s3 v1crop", "_batt3_s3.png", (639, 542, 1124, 1027)),
    ("_batt4_s2 v1crop", "_batt4_s2.png", (639, 542, 1124, 1027)),
    ("_lk7k_s0 v3crop", "_lk7k_batt_s0.png", (546, 195, 1032, 681)),
    ("_batt_fe ALL", "_batt_fe.png", None),
    ("_batt_fe2 ALL", "_batt_fe2.png", None),
]
for tag, name, box in jobs:
    p = os.path.join(TMP, name)
    im = Image.open(p).convert("RGB")
    W, H = im.size
    arr = np.asarray(im).astype(np.int16)
    orange = int(((arr[..., 0] > 170) & (arr[..., 1] > 70) & (arr[..., 1] < 190) & (arr[..., 2] < 140)).sum())
    om = ((arr[..., 0] > 170) & (arr[..., 1] > 70) & (arr[..., 1] < 190) & (arr[..., 2] < 140))
    ys, xs = np.where(om)
    ob = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(xs) else None
    rgb = arr
    if box: rgb = arr[box[1]:box[3], box[0]:box[2]]
    lum = rgb.mean(axis=2)
    orm = ((rgb[..., 0] > 170) & (rgb[..., 1] > 70) & (rgb[..., 1] < 190) & (rgb[..., 2] < 140)).astype(np.float32) * 255
    print(f"===== {tag} ({W}x{H} orange={orange} orangeBBox={ob}) =====")
    print(ascii_map(lum))
    print("--- ORANGE ---")
    print(ascii_map(orm))
    print()
