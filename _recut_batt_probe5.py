"""临时：全部候选帧 vs 现有三语 PNG 内卡区 MAE 匹配（含 1080 帧）。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

cur = {}
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGBA")
    inner = im.crop((28, 28, 484, 484)).resize((128, 128), Image.LANCZOS)
    cur[lang] = np.asarray(inner.convert("RGB")).astype(np.float32)

results = []
for f in sorted(glob.glob(os.path.join(TMP, "*.png"))):
    try:
        im = Image.open(f).convert("RGB")
    except Exception:
        continue
    W, H = im.size
    arr = np.asarray(im).astype(np.int16)
    orange = int(((arr[..., 0] > 180) & (arr[..., 1] > 80) & (arr[..., 1] < 190) & (arr[..., 2] < 130)).sum())
    if orange < 8000: continue
    lum = arr.mean(axis=2)
    wm = lum > 230
    rows = wm.sum(axis=1); cols = wm.sum(axis=0)
    ys = np.where(rows > W * 0.15)[0]
    if len(ys) < 50: continue
    xs = np.where(cols > H * 0.10)[0]
    if len(xs) < 50: continue
    boxes = []
    if W == 1208: boxes.append(("v1", (639, 542, 1124, 1027)))
    if W == 1080: boxes.append(("v3", (546, 195, 1032, 681)))
    # 自适应紧框：白行跨度 x 白列跨度，强制方形（取大边居中）
    l, r0, t, b = int(xs[0]), int(xs[-1]), int(ys[0]), int(ys[-1])
    side = max(r0 - l, b - t) + 1
    cx, cy = (l + r0) // 2, (t + b) // 2
    boxes.append(("tight", (cx - side // 2, cy - side // 2, cx - side // 2 + side, cy - side // 2 + side)))
    for bname, box in boxes:
        x0, y0, x1, y1 = box
        if x0 < 0 or y0 < 0 or x1 > W or y1 > H: continue
        crop = im.crop(box).resize((128, 128), Image.LANCZOS)
        a = np.asarray(crop).astype(np.float32)
        scores = {lang: float(np.abs(a - cur[lang]).mean()) for lang in cur}
        best = min(scores, key=scores.get)
        results.append((scores[best], best, os.path.basename(f), bname, box, {k: round(v, 1) for k, v in scores.items()}))

results.sort()
for sc, best, name, bname, box, scores in results[:18]:
    print(f"MAE={sc:5.1f} -> {best} | {name} box={bname}{box} {scores}")
print(f"... 共 {len(results)} 个候选")
