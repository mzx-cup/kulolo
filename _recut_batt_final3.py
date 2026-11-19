"""临时：battery_{zh,en,ar}.png 重抠最终版 3 —— r=63 圆角 + 半透明边泛白（消角部暗残留）。
产出 → 自校验 → 备份原图 → 覆盖 web-src/public/cards/。"""
import os, shutil
import numpy as np
from PIL import Image, ImageDraw

CARDS = r"D:\代码\phone-remote\web-src\public\cards"
OUT = r"D:\代码\.dsh-tmp\_recut_out"
BAK = r"D:\代码\.dsh-tmp\_recut_orig_backup"
os.makedirs(OUT, exist_ok=True); os.makedirs(BAK, exist_ok=True)
L, T, R, B = 28, 28, 483, 483
MASK_R = 63

def rounded_mask(size, radius, ss=4):
    W, H = size
    m = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, W * ss - 1, H * ss - 1], radius=radius * ss, fill=255)
    return m.resize((W, H), Image.LANCZOS)

ok_all = True
for lang in ("zh", "en", "ar"):
    src = os.path.join(CARDS, f"battery_{lang}.png")
    bak = os.path.join(BAK, f"battery_{lang}.png")
    if not os.path.exists(bak):
        shutil.copy2(src, bak)
    im = Image.open(src).convert("RGBA")
    crop = im.crop((L, T, R + 1, B + 1))
    cut = crop.copy()
    cut.putalpha(rounded_mask(crop.size, MASK_R))
    out = cut.resize((512, 512), Image.LANCZOS)
    o = np.asarray(out).copy()
    # 半透明像素的 RGB 泛白：卡片边缘本就是白色，杜绝暗色从半透明边透出
    partial = o[..., 3] < 255
    o[..., 0][partial] = 255; o[..., 1][partial] = 255; o[..., 2][partial] = 255
    out = Image.fromarray(o, "RGBA")
    dst = os.path.join(OUT, f"battery_{lang}.png")
    out.save(dst)
    # 自校验
    a2 = np.asarray(out).astype(np.float32)
    ol = a2[..., :3].mean(axis=2); oa = a2[..., 3]
    opaque = oa > 128
    corner_a = [int(oa[0, 0]), int(oa[0, -1]), int(oa[-1, 0]), int(oa[-1, -1])]
    sides = {}
    for name, sl in (("top", (slice(0, 6), slice(None))), ("bottom", (slice(-6, None), slice(None))),
                     ("left", (slice(None), slice(0, 6))), ("right", (slice(None), slice(-6, None)))):
        sub_l = ol[sl]; sub_o = opaque[sl]
        sides[name] = int(((sub_l < 150) & sub_o).sum())
    orange = int(((a2[..., 0] > 200) & (a2[..., 1] > 90) & (a2[..., 1] < 190) & (a2[..., 2] < 90) & opaque).sum())
    ok = corner_a == [0, 0, 0, 0] and sum(sides.values()) == 0 and orange > 38000
    ok_all &= ok
    print(f"== {lang}: corner_alpha={corner_a} dark_edge_sides={sides} orange={orange} opaque={opaque.mean():.3f} ok={ok}")
    # 覆盖到 public/cards
    shutil.copy2(dst, src)
    print(f"   copied -> {src} ({os.path.getsize(src)} bytes)")
print("ALL OK:", ok_all)
