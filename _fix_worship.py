"""礼拜模式三语卡重抠（不触发卡片）。

问题（实测）：worship_mode_zh.png 当初裁切框偏了，卡体只占正中 401x401，
四周 31~79px 是暗红背景（红棕，G≈B<<R 且暗），污染达 30%；
en/ar 卡体铺满全幅，只在最底 2 行有暗红带。

修法（与停电/省电/恢复卡同一条管线）：
1. 用「暗红背景」判据 (R>G+25 & R>B+25 & |G-B|<15 & 平均<145) 找卡体真实 bbox
   —— 该判据不会误伤卡面暖沙 [204,164,104]（G>>B）与 cream/teal；
2. 裁到卡体（四周内缩 SKIP，避开卡缘抗锯齿混色）；
3. 放大到 512x512（卡体本是方形 2*2 卡，圆角随之等比放大）；
4. 重画圆角遮罩（半径放大后自动拟合 ≈70，与 en/ar 一致）；
5. 边缘夹取：圆角外 RGB 用同行/同列最近内侧像素填充，防透明区渗色。
"""
from __future__ import annotations

import glob
import os

import numpy as np
from PIL import Image

OUT = 512
# 不内缩、不强行方形：卡体 bbox 已经是圆角矩形的外接框，内缩会让裁切框相对卡体
# 圆弧错位（实测 SKIP=3 时 zh 圆角拟合失真到 40、en/ar 到 63，真值≈70）；
# 强行方形会把 en/ar 底部 2 行暗红带算进卡体。
FIXED_RADIUS = 69.0  # 卡面圆角＝13.5% 卡宽（en/ar 已知干净值），不拟合（拟合对复杂卡面不可靠）


def bgmask(rgb: np.ndarray) -> np.ndarray:
    r = rgb[:, :, 0].astype(int)
    g = rgb[:, :, 1].astype(int)
    b = rgb[:, :, 2].astype(int)
    avg = (r + g + b) / 3.0
    return (r > g + 25) & (r > b + 25) & (np.abs(g - b) < 15) & (avg < 145)


def fill_bg_rowwise(rgb: np.ndarray) -> np.ndarray:
    """把暗红背景像素用最近卡色填掉（水平 + 垂直边缘填充 + 内部残渣迭代）。

    卡体裁出后，红只剩在圆角弧段、边缘混色、en/ar 底部红带、以及 mosque 阴影边的
    残渣。水平/垂直边缘填充清外侧，迭代填充清内部残渣（只补暗红、不碰青绿/奶油/
    暖沙卡色，判据见 bgmask）。
    """
    out = rgb.astype(np.int32).copy()
    h, w = out.shape[:2]

    def is_bg(y, x):
        r, g, b = out[y, x]
        avg = (r + g + b) / 3.0
        return (r > g + 25) and (r > b + 25) and (abs(g - b) < 15) and (avg < 145)

    # 水平：每行左右外侧填最近卡色
    for y in range(h):
        xs = [x for x in range(w) if not is_bg(y, x)]
        if xs:
            x0, x1 = xs[0], xs[-1]
            for x in range(x0):
                out[y, x] = out[y, x0]
            for x in range(x1 + 1, w):
                out[y, x] = out[y, x1]
    # 垂直：每列上下外侧填最近卡色（清底部整行红带）
    for x in range(w):
        ys = [y for y in range(h) if not is_bg(y, x)]
        if ys:
            y0, y1 = ys[0], ys[-1]
            for y in range(y0):
                out[y, x] = out[y0, x]
            for y in range(y1 + 1, h):
                out[y, x] = out[y1, x]
    # 迭代：清内部残渣暗红点
    for _ in range(24):
        pts = [(y, x) for y in range(h) for x in range(w) if is_bg(y, x)]
        if not pts:
            break
        changed = False
        for y, x in pts:
            acc = []
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w and (dy or dx) and not is_bg(yy, xx):
                        acc.append(out[yy, xx, :3])
            if acc:
                out[y, x, :3] = np.mean(acc, axis=0)
                changed = True
        if not changed:
            break
    return out.astype(np.float32)


def card_bbox(arr: np.ndarray) -> tuple[int, int, int, int]:
    rgb = arr[:, :, :3]
    al = arr[:, :, 3]
    bg = bgmask(rgb) & (al > 200)
    rows = [bg[y].mean() for y in range(arr.shape[0])]
    cols = [bg[:, x].mean() for x in range(arr.shape[1])]
    cr = [y for y in range(arr.shape[0]) if rows[y] < 0.25]
    cc = [x for x in range(arr.shape[1]) if cols[x] < 0.25]
    return min(cc), min(cr), max(cc), max(cr)


def fit_radius(alpha: np.ndarray) -> float:
    pts = []
    for y in range(0, 200):
        idx = np.where(alpha[y] >= 128)[0]
        if len(idx):
            pts.append((idx[0], y))
    best = None
    for R in np.arange(40, 110, 0.5):
        cx = cy = R
        err, n = 0.0, 0
        for (x, y) in pts:
            if y <= cy:
                err += (np.hypot(x - cx, y - cy) - R) ** 2
                n += 1
        if n:
            m = err / n
            if best is None or m < best[1]:
                best = (R, m, n)
    return best[0]


def rounded_mask(size: int, radius: float, ss: int = 4) -> np.ndarray:
    big = size * ss
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32) + 0.5
    r = radius * ss
    dx = np.maximum(np.maximum(r - xx, xx - (big - r)), 0.0)
    dy = np.maximum(np.maximum(r - yy, yy - (big - r)), 0.0)
    d = np.hypot(dx, dy)
    m = np.clip(r - d, 0.0, 1.0)
    return m.reshape(size, ss, size, ss).mean(axis=(1, 3)).astype(np.float32)


def clamp_rgb(rgb: np.ndarray, solid: np.ndarray) -> np.ndarray:
    """圆角外 RGB 用同行最近内侧像素填充（水平夹取，四角被同行内侧色补满）。"""
    h, w = solid.shape
    out = rgb.copy()
    for y in range(h):
        xs = np.where(solid[y])[0]
        if xs.size == 0:
            continue
        x0, x1 = xs[0], xs[-1]
        out[y, :x0] = rgb[y, x0]
        out[y, x1 + 1 :] = rgb[y, x1]
    return out


def fix(path: str) -> dict:
    im = Image.open(path).convert("RGBA")
    arr = np.array(im).astype(int)
    x0, y0, x1, y1 = card_bbox(arr)
    # 精确裁到卡体 bbox（不强行方形、不内缩）：bbox 已是圆角矩形外接框，
    # 内缩会让裁切框与卡体圆弧错位（SKIP=3 时 zh 圆角拟合失真到 40），强行方形
    # 会把 en/ar 底部 2 行暗红带算进卡体。再等比放到 512。
    crop = im.crop((x0, y0, x1 + 1, y1 + 1)).resize((OUT, OUT), Image.LANCZOS)

    a = np.array(crop).astype(np.float32)
    rgb = a[:, :, :3]
    a_orig = a[:, :, 3] / 255.0

    # 先把残留暗红背景像素用同行最近卡色填掉（圆角外的弧段、边缘 1px 混色），
    # 再套圆角——否则透明区的红 RGB 会在抗锯齿边渗出。
    rgb = fill_bg_rowwise(rgb)

    R = FIXED_RADIUS  # 不拟合：拟合函数对复杂卡面不可靠（en/ar mse 也高达 52）
    m = rounded_mask(OUT, R)
    solid = m > 0.999
    rgb = clamp_rgb(rgb, solid)
    a_new = np.minimum(a_orig, m)

    out = np.dstack([rgb, a_new * 255.0]).clip(0, 255).astype(np.uint8)
    Image.fromarray(out, "RGBA").save(path, optimize=True)

    # 残留统计：理想圆角外 alpha>0.02 的像素，及其中暗红背景
    yy, xx = np.mgrid[0:OUT, 0:OUT].astype(np.float32) + 0.5
    dx = np.maximum(np.maximum(R - xx, xx - (OUT - R)), 0.0)
    dy = np.maximum(np.maximum(R - yy, yy - (OUT - R)), 0.0)
    outside = np.hypot(dx, dy) > R
    resid = (a_new > 0.02) & outside
    nres = int(resid.sum())
    nbg = int((resid & bgmask(out[:, :, :3].astype(int))).sum()) if nres else 0
    return {
        "file": os.path.basename(path),
        "bbox": (x0, y0, x1, y1),
        "R": round(float(R), 1),
        "resid": nres,
        "resid_bg": nbg,
        "bytes": os.path.getsize(path),
    }


def main() -> None:
    for pat in [
        r"D:\代码\phone-remote\web-src\public\cards\worship_mode_*.png",
        r"D:\代码\phone-remote\web\cards\worship_mode_*.png",
    ]:
        files = sorted(glob.glob(pat))
        if not files:
            print(f"[skip] {pat}")
            continue
        print(f"== {pat} ({len(files)})")
        for f in files:
            r = fix(f)
            print(
                f"  {r['file']:22s} bbox={r['bbox']} "
                f"R={r['R']} 弧外残留={r['resid']}(背景{r['resid_bg']}) {r['bytes']}B"
            )


if __name__ == "__main__":
    main()
