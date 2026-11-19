"""临时：精确测量现有抠图的暗环宽度 + 原始帧卡片 bbox + 语言归属。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

def white_bbox(arr):
    """arr: HxWx3 int。返回白卡 bbox (l,t,r,b) 或 None。"""
    wm = arr.mean(axis=2) > 230
    rows = wm.sum(axis=1); cols = wm.sum(axis=0)
    w = arr.shape[1]
    ys = np.where(rows > w * 0.3)[0]
    if len(ys) == 0: return None
    segs, s = [], ys[0]
    for i in range(1, len(ys)):
        if ys[i] != ys[i-1] + 1: segs.append((s, ys[i-1])); s = ys[i]
    segs.append((s, ys[-1]))
    t, b = max(segs, key=lambda z: z[1]-z[0])
    band = wm[t:b+1]
    xs = np.where(band.sum(axis=0) > (b-t)*0.7)[0]
    if len(xs) == 0: return None
    return int(xs[0]), int(t), int(xs[-1]), int(b)

print("== 现有抠图：白卡 bbox 与暗环 ==")
inner_fp = {}
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGBA")
    a = np.asarray(im).astype(np.int16)
    rgb, al = a[..., :3], a[..., 3]
    bb = white_bbox(rgb)
    l, t, r, b = bb
    print(f"{lang}: 512x512 白卡bbox=({l},{t})-({r},{b}) {r-l+1}x{b-t+1} 暗环: top={t} left={l} right={511-r} bottom={511-b}")
    inner = rgb[t:b+1, l:r+1]
    g = np.asarray(Image.fromarray(inner.astype(np.uint8)).convert("L").resize((40, 40), Image.LANCZOS)).astype(np.float32)
    inner_fp[lang] = (g - g.mean()) / (g.std() + 1e-6)

print()
print("== 原始帧：卡片位置 + 语言匹配 ==")
cands = sorted(glob.glob(os.path.join(TMP, "_batt*_s*.png"))) + sorted(glob.glob(os.path.join(TMP, "_lk7k_batt_s*.png")))
for extra in ("_try.png", "_bcard_raw.png", "_base_card.png", "_bcard.png"):
    p = os.path.join(TMP, extra)
    if os.path.exists(p): cands.append(p)

seen = set()
for f in cands:
    im = Image.open(f).convert("RGB")
    arr = np.asarray(im).astype(np.int16)
    orange = int(((arr[..., 0] > 200) & (arr[..., 1] > 90) & (arr[..., 1] < 190) & (arr[..., 2] < 120)).sum())
    if orange < 20000: continue
    bb = white_bbox(arr)
    if bb is None: continue
    l, t, r, b = bb
    if (r-l) < 300 or (b-t) < 300: continue
    crop = Image.fromarray(arr[t:b+1, l:r+1].astype(np.uint8))
    g = np.asarray(crop.convert("L").resize((40, 40), Image.LANCZOS)).astype(np.float32)
    fp = (g - g.mean()) / (g.std() + 1e-6)
    scores = {lang: float(np.abs(fp - inner_fp[lang]).mean()) for lang in inner_fp}
    best = min(scores, key=scores.get)
    key = (os.path.basename(f).split("_s")[0], bb)
    tag = "" if key not in seen else " (dup)"
    seen.add(key)
    print(f"{os.path.basename(f)}: bbox=({l},{t})-({r},{b}) {r-l+1}x{b-t+1} orange={orange} match={best} "
          f"sc={ {k: round(v, 3) for k, v in scores.items()} }{tag}")
