"""临时：从现有 battery_{zh,en,ar}.png 离线重抠卡面（不触发卡片）。
步骤：细剖面定卡 bbox -> 角部拟合圆角 -> 裁切+圆角遮罩 -> 512x512 -> 自校验。
输出到 .dsh-tmp/_recut_out/ 供审阅，确认后再覆盖 public/cards。
"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw

CARDS = r"D:\代码\phone-remote\web-src\public\cards"
OUT = r"D:\代码\.dsh-tmp\_recut_out"
os.makedirs(OUT, exist_ok=True)

def white_frac(arr, thr=200, axis=1):
    m = (arr > thr)
    return m.mean(axis=axis)

def fit_radius(crop_lum, l, t, r0, b):
    """在 bbox 的左上角 140x140 区域用白掩码拟合圆角半径。"""
    best = (-1, 0)
    ch = min(140, b - t + 1); cw = min(140, r0 - l + 1)
    sub = crop_lum[:ch, :cw]
    content = sub > 200
    for rad in range(20, 120):
        m = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, cw - 1, ch - 1], radius=rad, fill=255)
        mk = np.asarray(m) > 127
        inter = (mk & content).sum(); union = (mk | content).sum()
        iou = inter / union if union else 0
        if iou > best[0]:
            best = (iou, rad)
    return best

def rounded_mask(size, radius, ss=4):
    W, H = size
    m = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, W * ss - 1, H * ss - 1], radius=radius * ss, fill=255)
    return m.resize((W, H), Image.LANCZOS)

for lang in ("zh", "en", "ar"):
    src = os.path.join(CARDS, f"battery_{lang}.png")
    im = Image.open(src).convert("RGB")
    a = np.asarray(im).astype(np.float32)
    lum = a.mean(axis=2)
    H, W = lum.shape
    rf = white_frac(lum, axis=1)   # 每行白占比
    cf = white_frac(lum, axis=0)   # 每列白占比
    rows = np.where(rf > 0.30)[0]
    cols = np.where(cf > 0.30)[0]
    t, b = int(rows.min()), int(rows.max())
    l, r0 = int(cols.min()), int(cols.max())
    print(f"== {lang}: rows>0.3 -> [{t}..{b}]  cols>0.3 -> [{l}..{r0}]  size {r0-l+1}x{b-t+1}")
    print("   row frac 440-511:", [round(float(rf[y]), 2) for y in range(440, 512, 4)])
    print("   col frac 440-511:", [round(float(cf[x]), 2) for x in range(440, 512, 4)])
    crop = im.crop((l, t, r0 + 1, b + 1))
    cl = np.asarray(crop.convert("RGB")).astype(np.float32).mean(axis=2)
    iou, rad = fit_radius(cl, l, t, r0, b)
    print(f"   corner fit on crop: r={rad} IoU={iou:.4f}")
    # 裁切 + 圆角遮罩（radius 直接用拟合值，遮罩 SS=4 抗锯齿）
    mask = rounded_mask(crop.size, rad)
    cut = crop.convert("RGBA")
    cut.putalpha(mask)
    out512 = cut.resize((512, 512), Image.LANCZOS)
    dst = os.path.join(OUT, f"battery_{lang}.png")
    out512.save(dst)
    # ---- 自校验 ----
    arr = np.asarray(out512).astype(np.float32)
    al = arr[..., 3]; lum2 = arr[..., :3].mean(axis=2)
    opaque = al > 128
    corners = [(0, 0), (0, 511), (511, 0), (511, 511)]
    corner_a = [int(al[y, x]) for (x, y) in corners]
    # 边缘 3px 内不透明像素的最小亮度（应为白色 >=200，除非是透明角）
    def edge_min(strip_lum, strip_a):
        m = strip_a > 128
        return float(strip_lum[m].min()) if m.any() else -1
    e_top = edge_min(lum2[:4, :], al[:4, :]); e_bot = edge_min(lum2[-4:, :], al[-4:, :])
    e_left = edge_min(lum2[:, :4], al[:, :4]); e_right = edge_min(lum2[:, -4:], al[:, -4:])
    dark_in = int(((lum2 < 120) & opaque).sum())
    orange = int(((arr[..., 0] > 200) & (arr[..., 1] > 90) & (arr[..., 1] < 190) & (arr[..., 2] < 90) & opaque).sum())
    print(f"   verify: corner_alpha={corner_a} edge_min(top={e_top:.0f} bot={e_bot:.0f} left={e_left:.0f} right={e_right:.0f}) dark_opaque={dark_in} orange_px={orange} opaque={opaque.mean():.3f}")
    print(f"   saved {dst} ({os.path.getsize(dst)} bytes)")
print("done")
