"""临时：battery_{zh,en,ar}.png 离线重抠最终版（不触发卡片）。
卡体 bbox=(28,28)-(483,483) 456x456；圆角按白边界弧拟合；遮罩 SS=4；自校验后输出 _recut_out/。
"""
import os
import numpy as np
from PIL import Image, ImageDraw

CARDS = r"D:\代码\phone-remote\web-src\public\cards"
OUT = r"D:\代码\.dsh-tmp\_recut_out"
os.makedirs(OUT, exist_ok=True)

# 兄弟卡尺寸惯例
print("== sibling dims:")
dims = {}
for f in sorted(os.listdir(CARDS)):
    if f.endswith(".png"):
        d = Image.open(os.path.join(CARDS, f)).size
        dims[d] = dims.get(d, 0) + 1
for d, n in sorted(dims.items(), key=lambda kv: -kv[1]):
    print("   ", d, "x", n)
OUT_SIZE = 512 if dims.get((512, 512), 0) >= sum(dims.values()) / 2 else 456
print("   -> out size:", OUT_SIZE)

def arc_radius(lum, al, ox, oy, flip_x=False, flip_y=False):
    """从卡角 (ox,oy) 沿边方向量白边界偏移，最小二乘拟合半径。"""
    pts = []
    H, W = lum.shape
    for d in range(1, 70):
        y = oy + (-d if flip_y else d)
        if not (0 <= y < H): break
        row = (al[y] > 128) & (lum[y] > 200)
        xs = np.where(row)[0]
        if len(xs) == 0: break
        x0 = xs.max() if flip_x else xs.min()
        off = (ox - x0) if flip_x else (x0 - ox)
        pts.append((d, off))
    best = (1e18, 0)
    for r in range(25, 110):
        err = 0.0
        for d, off in pts:
            if d >= r:
                pred = 0.0
            else:
                pred = r - (r * r - (r - d) * (r - d)) ** 0.5
            err += (pred - off) ** 2
        if err < best[0]:
            best = (err, r)
    return best[1], pts[:6]

def rounded_mask(size, radius, ss=4):
    W, H = size
    m = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, W * ss - 1, H * ss - 1], radius=radius * ss, fill=255)
    return m.resize((W, H), Image.LANCZOS)

for lang in ("zh", "en", "ar"):
    src = os.path.join(CARDS, f"battery_{lang}.png")
    im = Image.open(src).convert("RGBA")
    arr = np.asarray(im).astype(np.float32)
    lum = arr[..., :3].mean(axis=2); al = arr[..., 3]
    L, T, R, B = 28, 28, 483, 483
    radii = []
    for name, (ox, oy, fx, fy) in {
        "TL": (L, T, False, False), "TR": (R, T, True, False),
        "BL": (L, B, False, True), "BR": (R, B, True, True)}.items():
        r, pts = arc_radius(lum, al, ox, oy, fx, fy)
        radii.append(r)
        if lang == "zh":
            print(f"   corner {name}: r={r} samples={pts}")
    rad = int(round(sum(radii) / 4))
    print(f"== {lang}: corners r={radii} -> use {rad - 1}")
    crop = im.crop((L, T, R + 1, B + 1))
    mask = rounded_mask(crop.size, rad - 1)
    cut = crop.copy()
    cut.putalpha(mask)
    out = cut.resize((OUT_SIZE, OUT_SIZE), Image.LANCZOS) if OUT_SIZE != 456 else cut
    dst = os.path.join(OUT, f"battery_{lang}.png")
    out.save(dst)
    # 自校验
    o = np.asarray(out).astype(np.float32)
    ol = o[..., :3].mean(axis=2); oa = o[..., 3]
    opaque = oa > 128
    corner_a = [int(oa[0, 0]), int(oa[0, -1]), int(oa[-1, 0]), int(oa[-1, -1])]
    # 边缘 6px 环带内不透明且暗(<150)的像素数——应接近 0（只允许卡片自身内容的暗像素边缘？不该有）
    band = np.zeros_like(opaque); band[:6, :] = True; band[-6:, :] = True; band[:, :6] = True; band[:, -6:] = True
    dark_edge = int(((ol < 150) & opaque & band).sum())
    edge_min = float(ol[opaque & band].min()) if (opaque & band).any() else -1
    orange = int(((o[..., 0] > 200) & (o[..., 1] > 90) & (o[..., 1] < 190) & (o[..., 2] < 90) & opaque).sum())
    print(f"   verify: corner_alpha={corner_a} edge_min={edge_min:.0f} dark_edge_px={dark_edge} orange={orange} opaque={opaque.mean():.3f} size={out.size} bytes={os.path.getsize(dst)}")

# ASCII 预览 zh 输出
o = np.asarray(Image.open(os.path.join(OUT, "battery_zh.png")).convert("RGBA")).astype(np.float32)
ol = o[..., :3].mean(axis=2); oa = o[..., 3]
print("== zh output ASCII (space=white, #=dark, X=transparent):")
for yy in range(33):
    line = ""
    for xx in range(64):
        y = min(int(yy * 512 / 33), 511); x = min(int(xx * 512 / 64), 511)
        if oa[y, x] < 128: line += "X"
        else: line += " " if ol[y, x] >= 200 else ("." if ol[y, x] >= 120 else "#")
    print("   " + line)
print("done")
