"""把标题区渲染成 ASCII 亮度图（文本可读），肉眼级确认文字笔画完整、未被裁切。
亮=字符密集，暗=空格。对比 修复后 vs 备份原图。
"""
from __future__ import annotations
import numpy as np
from PIL import Image

WORSHIP = r"D:\代码\phone-remote\web-src\public\cards"
BAK = r"D:\代码\phone-remote\_worship_bak"
RAMP = " .:-=+*#%@"

def ascii_region(path, box, cols=76, rows=22):
    im = Image.open(path).convert("L").crop(box).resize((cols, rows), Image.LANCZOS)
    a = np.asarray(im).astype(float)
    lo, hi = a.min(), a.max()
    a = (a - lo) / max(1e-6, hi - lo)
    out = []
    for r in a:
        out.append("".join(RAMP[min(9, int(v * 9.999))] for v in r))
    return out

for name in ["zh", "en", "ar"]:
    for tag, base, box in [
        ("修复后", WORSHIP, None),
        ("备份原图", BAK, None),
    ]:
        p = rf"{base}\worship_mode_{name}.png"
        im = Image.open(p)
        w, h = im.size
        box = (int(w*0.10), int(h*0.06), int(w*0.90), int(h*0.34))
        lines = ascii_region(p, box)
        print(f"\n===== {name} {tag} 标题区 =====")
        for ln in lines:
            print("|" + ln + "|")
