"""临时：定位三语电量卡的原始整屏截图 + 量化现有抠图脏边。纯离线，不碰设备。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

print("== 现有抠图脏边量化 ==")
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGBA")
    a = np.asarray(im).astype(np.int16)
    rgb, al = a[..., :3], a[..., 3]
    ys = np.where((al > 128).any(axis=1))[0]; xs = np.where((al > 128).any(axis=0))[0]
    print(f"-- {lang} {im.size} opaque bbox=({xs[0]},{ys[0]})-({xs[-1]},{ys[-1]})")
    for name, sl in (("top", (slice(ys[0], ys[0]+3), slice(xs[0]+40, xs[-1]-40))),
                     ("bottom", (slice(ys[-1]-2, ys[-1]+1), slice(xs[0]+40, xs[-1]-40))),
                     ("left", (slice(ys[0]+40, ys[-1]-40), slice(xs[0], xs[0]+3))),
                     ("right", (slice(ys[0]+40, ys[-1]-40), slice(xs[-1]-2, xs[-1]+1)))):
        reg, ra = rgb[sl], al[sl]
        m = ra > 128
        if not m.any():
            print(f"   {name}: all-transparent"); continue
        mean = reg[m].mean(axis=0)
        grayish = int(((np.abs(reg - np.array([206, 209, 220])).max(axis=2) < 35) & m).sum())
        darkish = int(((reg.mean(axis=2) < 180) & m).sum())
        print(f"   {name}: mean={mean.round(0)} grayish={grayish} darkish={darkish} of {int(m.sum())}")
    for cname, (cy, cx) in (("TL", (ys[0], xs[0])), ("TR", (ys[0], xs[-1]-59)),
                            ("BL", (ys[-1]-59, xs[0])), ("BR", (ys[-1]-59, xs[-1]-59))):
        reg, ra = rgb[cy:cy+60, cx:cx+60], al[cy:cy+60, cx:cx+60]
        m = ra > 128
        if not m.any():
            print(f"   corner {cname}: fully transparent"); continue
        nonwhite = int(((reg.mean(axis=2) < 235) & m).sum())
        mean = reg[m].mean(axis=0)
        print(f"   corner {cname}: opaque={int(m.sum())} nonwhite={nonwhite} mean={mean.round(0)}")

print()
print("== 候选原始截图：找电量卡 + 匹配语言 ==")

def fingerprint(im):
    g = np.asarray(im.convert("L").resize((48, 48), Image.LANCZOS)).astype(np.float32)
    return (g - g.mean()) / (g.std() + 1e-6)

fps = {lang: fingerprint(Image.open(os.path.join(CARDS, f"battery_{lang}.png")))
       for lang in ("zh", "en", "ar")}

cands = sorted(glob.glob(os.path.join(TMP, "_batt*_s*.png")))
cands += sorted(glob.glob(os.path.join(TMP, "_lk7k_batt_s*.png")))
for extra in ("_try.png", "_bcard_raw.png", "_base_card.png", "_bcard.png"):
    p = os.path.join(TMP, extra)
    if os.path.exists(p):
        cands.append(p)

for f in cands:
    im = Image.open(f).convert("RGB")
    w, h = im.size
    arr = np.asarray(im).astype(np.int16)
    orange = int(((arr[..., 0] > 200) & (arr[..., 1] > 90) & (arr[..., 1] < 190) & (arr[..., 2] < 120)).sum())
    if orange < 800:
        print(f"{os.path.basename(f)} {w}x{h} orange={orange} -- 无电量卡")
        continue
    wm = arr.mean(axis=2) > 235
    rows = wm.sum(axis=1)
    ys2 = np.where(rows > 250)[0]
    if len(ys2) == 0:
        print(f"{os.path.basename(f)} {w}x{h} orange={orange} 白行不足")
        continue
    # 连续行段取最宽一段
    segs, s = [], ys2[0]
    for i in range(1, len(ys2)):
        if ys2[i] != ys2[i-1] + 1:
            segs.append((s, ys2[i-1])); s = ys2[i]
    segs.append((s, ys2[-1]))
    t, b = max(segs, key=lambda z: z[1]-z[0])
    band = wm[t:b+1]
    cols = band.sum(axis=0)
    xs2 = np.where(cols > (b-t)*0.5)[0]
    l, r = int(xs2[0]), int(xs2[-1])
    crop = im.crop((l, t, r+1, b+1))
    fp = fingerprint(crop)
    scores = {lang: float(np.abs(fp - fps[lang]).mean()) for lang in fps}
    best = min(scores, key=scores.get)
    print(f"{os.path.basename(f)} {w}x{h} orange={orange} bbox=({l},{t})-({r},{b}) {r-l+1}x{b-t+1} "
          f"match={best} scores={ {k: round(v, 2) for k, v in scores.items()} }")
