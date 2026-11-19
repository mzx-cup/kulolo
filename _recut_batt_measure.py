"""临时：精确测量现有 PNG 卡面 bbox、边缘过渡、圆角半径（IoU 拟合）。"""
import os
import numpy as np
from PIL import Image, ImageDraw

CARDS = r"D:\代码\phone-remote\web-src\public\cards"

def measure(path):
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(np.float32)
    lum = a.mean(axis=2)
    H, W = lum.shape
    def run_start(vals, thr=180, k=8):
        idx = np.where(vals > thr)[0]
        for i in idx:
            if (vals[i:i+k] > thr).all(): return int(i)
        return -1
    def run_end(vals, thr=180, k=8):
        idx = np.where(vals > thr)[0]
        for i in idx[::-1]:
            if (vals[max(i-k+1,0):i+1] > thr).all(): return int(i)
        return -1
    lefts, rights, tops, bottoms = [], [], [], []
    for y in range(H):
        s = run_start(lum[y]); e = run_end(lum[y])
        if s >= 0: lefts.append(s); rights.append(e)
    for x in range(W):
        s = run_start(lum[:, x]); e = run_end(lum[:, x])
        if s >= 0: tops.append(s); bottoms.append(e)
    l, r0, t, b = min(lefts), max(rights), min(tops), max(bottoms)
    print(f"{os.path.basename(path)}: card bbox=({l},{t})-({r0},{b}) {r0-l+1}x{b-t+1}")
    # 边缘剖面
    for tag, vals in (("top", lum[t-4:t+6, (l+r0)//2].tolist()),
                      ("bottom", lum[b-5:b+5, (l+r0)//2].tolist()),
                      ("left", lum[(t+b)//2, l-4:l+6].tolist()),
                      ("right", lum[(t+b)//2, r0-5:r0+5].tolist())):
        print(f"  edge {tag}: {[round(v) for v in vals]}")
    # 圆角 IoU 拟合
    crop = lum[t:b+1, l:r0+1]
    content = crop > 100  # 卡面（白/内容）vs 暗背景
    best = (-1, 0)
    ch, cw = crop.shape
    for rad in range(10, 130):
        m = Image.new("L", (cw, ch), 0)
        d = ImageDraw.Draw(m)
        d.rounded_rectangle([0, 0, cw-1, ch-1], radius=rad, fill=255)
        mk = np.asarray(m) > 127
        inter = (mk & content).sum(); union = (mk | content).sum()
        iou = inter / union
        if iou > best[0]: best = (iou, rad)
    print(f"  corner radius fit: r={best[1]} IoU={best[0]:.4f}")
    return (l, t, r0, b, best[1])

for lang in ("zh", "en", "ar"):
    measure(os.path.join(CARDS, f"battery_{lang}.png"))
    print()
