"""临时：battery_{zh,en,ar}.png 重抠最终版 2 —— 遮罩半径 63（卡弧 61 内切 2px）。
输出 _recut_out/，逐边校验暗残留。"""
import os
import numpy as np
from PIL import Image, ImageDraw

CARDS = r"D:\代码\phone-remote\web-src\public\cards"
OUT = r"D:\代码\.dsh-tmp\_recut_out"
os.makedirs(OUT, exist_ok=True)
L, T, R, B = 28, 28, 483, 483
MASK_R = 63  # 卡真实圆角 61，内切 2px，杜绝暗环残片

def rounded_mask(size, radius, ss=4):
    W, H = size
    m = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, W * ss - 1, H * ss - 1], radius=radius * ss, fill=255)
    return m.resize((W, H), Image.LANCZOS)

for lang in ("zh", "en", "ar"):
    src = os.path.join(CARDS, f"battery_{lang}.png")
    im = Image.open(src).convert("RGBA")
    crop = im.crop((L, T, R + 1, B + 1))
    mask = rounded_mask(crop.size, MASK_R)
    cut = crop.copy()
    cut.putalpha(mask)
    out = cut.resize((512, 512), Image.LANCZOS)
    dst = os.path.join(OUT, f"battery_{lang}.png")
    out.save(dst)
    o = np.asarray(out).astype(np.float32)
    ol = o[..., :3].mean(axis=2); oa = o[..., 3]
    opaque = oa > 128
    corner_a = [int(oa[0, 0]), int(oa[0, -1]), int(oa[-1, 0]), int(oa[-1, -1])]
    sides = {}
    for name, sl in (("top", (slice(0, 6), slice(None))), ("bottom", (slice(-6, None), slice(None))),
                     ("left", (slice(None), slice(0, 6))), ("right", (slice(None), slice(-6, None)))):
        sub_l = ol[sl]; sub_o = opaque[sl]
        dark = int(((sub_l < 150) & sub_o).sum())
        mn = float(sub_l[sub_o].min()) if sub_o.any() else -1
        sides[name] = (dark, round(mn))
    orange = int(((o[..., 0] > 200) & (o[..., 1] > 90) & (o[..., 1] < 190) & (o[..., 2] < 90) & opaque).sum())
    dark_all = int(((ol < 150) & opaque).sum())
    print(f"== {lang}: corner_alpha={corner_a} sides(dark,min)={sides} dark_opaque_total={dark_all} orange={orange} opaque={opaque.mean():.3f} bytes={os.path.getsize(dst)}")

# zh ASCII + 白边抽查
o = np.asarray(Image.open(os.path.join(OUT, "battery_zh.png")).convert("RGBA")).astype(np.float32)
ol = o[..., :3].mean(axis=2); oa = o[..., 3]
print("== zh output ASCII:")
for yy in range(33):
    line = ""
    for xx in range(64):
        y = min(int(yy * 512 / 33), 511); x = min(int(xx * 512 / 64), 511)
        if oa[y, x] < 128: line += "X"
        else: line += " " if ol[y, x] >= 200 else ("." if ol[y, x] >= 120 else "#")
    print("   " + line)
print("mid-edge lum samples: top row0 x256 =", round(float(ol[0, 256])), " bottom row511 x256 =", round(float(ol[511, 256])), " left y256 x0 =", round(float(ol[256, 0])), " right y256 x511 =", round(float(ol[256, 511])))
print("done")
