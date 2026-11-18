"""对比【备份原图的卡体】 vs 【修复后图】的细节量（高边缘像素数），证明文字/清真寺没被填掉。
高边缘 = 局部亮度标准差大 = 文字笔画、清真寺轮廓、按钮边缘。
"""
from __future__ import annotations
import numpy as np
from PIL import Image

WORSHIP = r"D:\代码\phone-remote\web-src\public\cards"
BAK = r"D:\代码\phone-remote\_worship_bak"

def detail(path, box=None):
    im = Image.open(path).convert("RGB")
    if box:
        im = im.crop(box)
    im = im.resize((256, 256), Image.LANCZOS)
    a = np.asarray(im).astype(float)
    lum = a.mean(axis=2)
    # 3x3 局部标准差
    from numpy.lib.stride_tricks import sliding_window_view
    win = sliding_window_view(lum, (3, 3))
    sd = win.std(axis=(2, 3))
    strong = int((sd > 8).sum())      # 强细节（文字/轮廓）
    mid = int(((sd > 3) & (sd <= 8)).sum())
    return strong, mid, int(sd.size)

# 备份原图的卡体 bbox（b76 测得）
BOX = {"zh": (31, 32, 431, 432), "en": (0, 0, 511, 509), "ar": (0, 0, 511, 509)}

print(f"{'图':<6}{'来源':<12}{'强细节':>8}{'中细节':>8}{'总像素':>10}")
for name in ["zh", "en", "ar"]:
    s1, m1, t = detail(rf"{BAK}\worship_mode_{name}.png", BOX[name])
    print(f"{name:<6}{'备份卡体':<12}{s1:>8}{m1:>8}{t:>10}")
    s2, m2, _ = detail(rf"{WORSHIP}\worship_mode_{name}.png")
    print(f"{name:<6}{'修复后':<12}{s2:>8}{m2:>8}{t:>10}")
    ratio = s2 / s1 if s1 else 0
    print(f"      -> 强细节比 = {ratio:.3f}  ({'OK 内容保留' if 0.7 <= ratio <= 1.4 else '⚠ 内容可能丢失'})")
