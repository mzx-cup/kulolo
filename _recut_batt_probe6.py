"""临时：语言判别像素掩码匹配——找出三语 PNG 各自的精确源帧。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

cur = {}
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGB")
    cur[lang] = np.asarray(im.crop((28, 28, 484, 484)).resize((256, 256), Image.LANCZOS)).astype(np.float32)

d1 = np.abs(cur["zh"] - cur["en"]).mean(axis=2)
d2 = np.abs(cur["en"] - cur["ar"]).mean(axis=2)
d3 = np.abs(cur["zh"] - cur["ar"]).mean(axis=2)
mask = ((d1 > 25) | (d2 > 25) | (d3 > 25))
print(f"语言判别像素 = {int(mask.sum())} / 65536")
ys, xs = np.where(mask)
if len(ys): print(f"判别区 bbox: ({xs.min()},{ys.min()})-({xs.max()},{ys.max()})")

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
    boxes = []
    if (W, H) == (1208, 2644): boxes.append(("v1", (639, 542, 1124, 1027)))
    if (W, H) == (1080, 2364): boxes.append(("v3", (546, 195, 1032, 681)))
    for bname, box in boxes:
        x0, y0, x1, y1 = box
        if x1 > W or y1 > H: continue
        a = np.asarray(im.crop(box).resize((256, 256), Image.LANCZOS)).astype(np.float32)
        scores = {lang: float(np.abs(a - cur[lang])[mask].mean()) for lang in cur}
        best = min(scores, key=scores.get)
        results.append((scores[best], best, os.path.basename(f), bname, {k: round(v, 2) for k, v in scores.items()}))

results.sort()
for sc, best, name, bname, scores in results[:15]:
    print(f"maskedMAE={sc:5.2f} -> {best} | {name} {bname} {scores}")
print(f"... 共 {len(results)} 个候选")
for name in ("_bcard.png", "_cmp_5.png", "_cmp_8.png"):
    p = os.path.join(TMP, name)
    if os.path.exists(p):
        st = os.stat(p)
        import datetime
        print(name, Image.open(p).size, datetime.datetime.fromtimestamp(st.st_mtime).strftime("%H:%M:%S"), st.st_size)
