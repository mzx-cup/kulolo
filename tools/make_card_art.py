"""把手机截出来的卡片图抠成透明底的卡片素材。

用法
-----
    python tools/make_card_art.py            # 生成全部素材
    python tools/make_card_art.py --probe    # 只打印分析结果，不写文件

为什么要抠
----------
卡片图是从手机截图里裁下来的，四周必然带着截图的「底」：这张图右侧和底部
是纯黑（截屏时被窗口圆角裁掉的区域），顶部和左上角是桌面的浅灰壁纸。
直接当 <img> 用会露出方块底，和深色 UI 撞得很脏。

除了命令行，后端采集实拍卡片图时也会直接调 `cutout_png(png_bytes)`，
把「整屏截图 → 裁出卡片区 → 抠成透明圆角」一步做完，前端拿到的就是
可以直接贴的素材，不用再在浏览器里做遮罩。

怎么认这张卡片的轮廓
--------------------
不用颜色阈值猜 —— 卡片顶部那片浅绿渐变（217,242,228）和桌面灰壁纸
（206,209,220）的 RGB 距离只有 ~32，任何容差都同时踩「漏进来」和「漏出去」
两个坑（实测过：容差 42 把卡片上半截挖掉，压到 25 又留下顶边没抠净）。

真正的落脚点是**卡片自带一道 1~2px 的亮色描边**（比周围亮 5~40 个亮度）。
所以用 top-hat（原图减开运算）把这道描边提出来：
  * 描边是闭合的圆角矩形 → 外接框就是卡片外接框；
  * 描边在四角的弧度 → 从顶边/左边的切点量出圆角半径。
拿到「框 + 半径」之后，alpha 用几何遮罩画，不依赖任何背景猜测，
再按描边厚度内缩，深色 UI 上就不会留一圈灰边。
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image

try:                       # 只有「靠描边猜轮廓」那条路需要 scipy
    from scipy import ndimage
except ImportError:        # noqa: BLE001
    ndimage = None         # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "资源" / "图片资源" / "_incoming"
OUT_DIR = ROOT / "web-src" / "public" / "cards"

# 源图 → 产物名。键是 _incoming 里的文件名（不含扩展名）。
JOBS: dict[str, str] = {
    "exam-bless-source": "exam-blessing",
}

OUT_SIZE = 512      # 产物边长：卡片在 UI 里最大放到 ~220px，2x 屏也够
SS = 4              # 超采样倍数，圆角遮罩先画大再缩小


# ── 找卡片轮廓 ───────────────────────────────────────────────────

def rim_mask(rgb: np.ndarray, strength: float = 4.0) -> np.ndarray:
    """用 top-hat 提取卡片那道亮色描边。

    卡片边缘是「一条比两侧都亮的窄线」，这正是 top-hat 的定义：
    原图减掉开运算，只留下比局部背景亮的小结构。周围一圈（黑边/灰壁纸）
    和卡片内部都比这道线暗，所以提出来是干净的闭合轮廓。
    """
    lum = rgb.mean(axis=2)
    opened = ndimage.grey_opening(lum, size=(5, 5))
    rim = (lum - opened) > strength
    # 闭合一下，把描边上的断点接起来；不做开运算，免得把细线本身抹掉
    return ndimage.binary_closing(rim, np.ones((3, 3), bool))


def measure_box(rim: np.ndarray) -> tuple[int, int, int, int]:
    """卡片外接框 (left, top, right, bottom)，右/下为开区间。

    只认「成行/成列」的描边像素：一条直边上有几十个点，噪点顶多几个。
    """
    h, w = rim.shape
    rows = rim.sum(axis=1)
    cols = rim.sum(axis=0)
    row_ok = np.nonzero(rows >= max(6, w * 0.25))[0]
    col_ok = np.nonzero(cols >= max(6, h * 0.25))[0]
    if len(row_ok) < 2 or len(col_ok) < 2:
        raise SystemExit(f"认不出卡片轮廓（行 {len(row_ok)} / 列 {len(col_ok)}）")
    return int(col_ok[0]), int(row_ok[0]), int(col_ok[-1]) + 1, int(row_ok[-1]) + 1


def measure_radius(rim: np.ndarray, box: tuple[int, int, int, int]) -> float:
    """量圆角半径：看圆弧在「顶边」和「左边」各自从哪儿开始。

    圆角矩形的几何关系很直接：圆弧与顶边相切于 (left + r, top)、
    与左边相切于 (left, top + r)。所以两条边各能量一次 r，取平均：

      * 沿顶边往右扫，描边第一次出现在离 left 多远 → 那是 x 方向的 r；
      * 沿左边往下扫，描边第一次出现在离 top 多远 → 那是 y 方向的 r。

    不拟合圆：直边上的描边点太多，最小二乘总被它们带偏（实测把 32px 的
    半径拟合成 6px）。也不追轮廓：描边是 1px 细线，走位有锯齿，逐行取
    「最左点」会在小抖动上提前退出。
    """
    left, top, right, bottom = box
    # 半张卡片的范围就够了，圆的直径不可能超过边长
    x_lim = int(min(right - left, (bottom - top)) // 2)
    y_lim = x_lim

    # ── x 方向：顶边那一行里，描边从哪个偏移开始 ──
    rx = None
    for dy in range(0, 4):                     # 顶边可能有 2~3px 厚，逐一试
        y = top + dy
        xs = np.nonzero(rim[y, left:left + x_lim])[0]
        if len(xs) < 4:                        # 太短，不是顶边
            continue
        # 顶边是连续的横线，取它第一段连续区间的起点
        first = int(xs[0])
        if first <= 1:
            continue                            # 已经贴着左边，说明这是左直边
        rx = float(first)
        break

    # ── y 方向：左边那一列里，描边从哪个偏移开始 ──
    ry = None
    for dx in range(0, 4):
        x = left + dx
        ys = np.nonzero(rim[top:top + y_lim, x])[0]
        if len(ys) < 4:
            continue
        first = int(ys[0])
        if first <= 1:
            continue
        ry = float(first)
        break

    got = [v for v in (rx, ry) if v is not None]
    if not got:
        # 一条直边都没认出来（图形太小/描边太弱），退回按比例估
        return float(max(2.0, min(right - left, bottom - top) * 0.13))
    return float(max(2.0, sum(got) / len(got)))


def rim_thickness(rim: np.ndarray, box: tuple[int, int, int, int]) -> int:
    """量描边有多厚（像素）：从外接框往里数，连续几行/列还满是描边。

    这道描边是「卡片边缘的 1~2px 高光」，不是卡片内容。留着它在深色底上
    会显出一圈浅色轮廓（尤其四个角和底边），所以最后要按它的厚度整体内缩。
    """
    left, top, right, bottom = box
    w, h = right - left, bottom - top

    def run_len(counts: list[int], need: int) -> int:
        n = 0
        for c in counts:
            if c < need:
                break
            n += 1
        return n

    # 每边最多看 4px
    top_n = run_len([int(rim[y, left:right].sum()) for y in range(top, top + 4)],
                    max(4, w // 4))
    bot_n = run_len([int(rim[y, left:right].sum()) for y in range(bottom - 1, bottom - 5, -1)],
                    max(4, w // 4))
    left_n = run_len([int(rim[top:bottom, x].sum()) for x in range(left, left + 4)],
                     max(4, h // 4))
    right_n = run_len([int(rim[top:bottom, x].sum()) for x in range(right - 1, right - 5, -1)],
                      max(4, h // 4))
    got = [v for v in (top_n, bot_n, left_n, right_n) if v > 0]
    if not got:
        return 1
    # 取中位数，个别边被圆角切断也不影响
    got.sort()
    return int(max(1, got[len(got) // 2]))


def rounded_mask(size: int, radius: float) -> np.ndarray:
    """超采样的圆角方形遮罩，返回 [0,1] 的 float。"""
    big = size * SS
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float64) + 0.5
    r = max(0.0, min(radius * SS, big / 2))
    cx = np.clip(xx, r, big - r)
    cy = np.clip(yy, r, big - r)
    d = np.hypot(xx - cx, yy - cy)
    m = np.clip(r - d + 0.5, 0.0, 1.0)      # 半个像素的软边，够抗锯齿
    return m.reshape(size, SS, size, SS).mean(axis=(1, 3))


# ── 去黑边（抠图的最后一公里）──────────────────────────────────
#
# 卡片是贴着桌面壁纸/黑底裁的：紧框外那 1~2px 的 RGB 已经把背景色混了进去，
# 画完圆角 alpha 之后就成了卡片边缘的一圈黑描边 —— 最外一行甚至是不透明的
# 纯黑，贴在深色 UI 上非常刺眼（春节卡就是这么脏的）。alpha 本身是对的，
# 不能动（动了圆弧会缺口），只能把被污染的 RGB 换成「从内侧真实像素扩散出来」
# 的颜色。实测（512 透明卡）：春节卡边缘暗像素 798 → 0，卡面内容一个像素不变。

_DIRS8 = ((1, 0), (-1, 0), (0, 1), (0, -1),
          (1, 1), (1, -1), (-1, 1), (-1, -1))


def _shift(a: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """纯 numpy 平移，移出画面的部分补 0（本机没有 scipy）。"""
    h, w = a.shape[:2]
    out = np.zeros_like(a)
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = (
        a[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)])
    return out


def _erode(mask: np.ndarray, times: int) -> np.ndarray:
    """8 邻域腐蚀 times 次，把「实心区」从边缘往里缩。"""
    m = mask.copy()
    for _ in range(max(0, times)):
        k = m.copy()
        for dy, dx in _DIRS8:
            k &= _shift(m, dy, dx)
        m = k
    return m


def _nearest_fill(rgb: np.ndarray, known: np.ndarray,
                  max_iter: int = 96) -> np.ndarray:
    """把 known 区之外的颜色，按「由外向内逐圈取 8 邻域均值」填满。

    不做插值拉伸、不缩放，所以卡片本体一个像素都不会被动；填出来的是内侧
    真实像素的自然延伸，比直接缩一圈（inset+resize）更保真。
    """
    cur = rgb.copy()
    filled = known.copy()
    for _ in range(max_iter):
        todo = ~filled
        if not todo.any():
            break
        cnt = np.zeros_like(cur)
        tot = np.zeros(cur.shape[:2], np.float32)
        for dy, dx in _DIRS8:
            nb = _shift(filled.astype(np.float32), dy, dx)
            cnt += _shift(cur, dy, dx) * nb[..., None]
            tot += nb
        new = todo & (tot > 0)
        if not new.any():
            break
        cur[new] = cnt[new] / tot[new][:, None]
        filled |= new
    return cur


def defringe_rgba(art: Image.Image, band: int = 2) -> Image.Image:
    """去掉圆角边缘被背景污染的那一圈 RGB，alpha 一个字不动。

    `band` = 从 alpha 实心区往里腐蚀几个像素作为「可信核心」：1 太浅（最外
    那条黑线还在），2 实测最干净，且不会把卡片自带的 1~2px 亮描边抹掉。
    """
    rgba = art.convert("RGBA")
    arr = np.asarray(rgba)
    al = arr[..., 3].astype(np.float32)
    core = _erode(al >= 250, band)
    if core.all() or not core.any():
        return rgba               # 没有软边（全实心 / 全透明），没什么可修
    rgb = arr[..., :3].astype(np.float32)
    est = _nearest_fill(rgb, core)
    out = rgb.copy()
    out[~core] = est[~core]
    return Image.fromarray(
        np.dstack([np.clip(out, 0, 255), al]).astype(np.uint8), "RGBA")


# ── 主流程 ───────────────────────────────────────────────────────

def cutout_rgb(rgb: np.ndarray, out_size: int = OUT_SIZE) -> Image.Image:
    """把一张「卡片 + 周围背景」的 RGB 图抠成透明圆角 RGBA。

    这是抠图的核心，也是 `cutout_png` / `process` 共用的实现。输入是任意
    尺寸的 RGB 数组（已经裁到卡片附近即可），输出统一成 out_size 正方形。

    认不出亮色描边时**不能原样返回**：实拍图里有些卡（如早安卡）根本没有
    那道描边，原样返回会让整块灰壁纸 + 底部黑色桌面全留着，白抠了。所以
    兜底改成「按图尺寸画一个标准圆角矩形」—— 裁切区本来就贴着卡片边界，
    固定比例的圆角足够干净，且不依赖任何颜色判断。
    """
    h, w, _ = rgb.shape
    # 认不出轮廓时的兜底几何
    fallback = (0, 0, w, h)

    def render(box, radius, thickness) -> Image.Image:
        inset = min(thickness + 1, max(1, min(box[2] - box[0], box[3] - box[1]) // 8))
        left, top = box[0] + inset, box[1] + inset
        right, bottom = box[2] - inset, box[3] - inset
        if right - left < 8 or bottom - top < 8:
            return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        flat = rgb[top:bottom, left:right]
        r = max(2.0, radius - inset)
        side = max(flat.shape[0], flat.shape[1])
        pad_v, pad_h = side - flat.shape[0], side - flat.shape[1]
        flat = np.pad(flat, ((0, pad_v), (0, pad_h), (0, 0)), mode="edge")
        mask = rounded_mask(side, r)
        out_rgb = Image.fromarray(np.clip(flat, 0, 255).astype(np.uint8), "RGB")
        out_a = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8), "L")
        big = side * SS
        out_rgb = out_rgb.resize((big, big), Image.LANCZOS).resize((out_size, out_size), Image.LANCZOS)
        out_a = out_a.resize((big, big), Image.LANCZOS).resize((out_size, out_size), Image.LANCZOS)
        result = out_rgb.convert("RGBA")
        result.putalpha(out_a)
        return defringe_rgba(result)

    try:
        rim = rim_mask(rgb)
        box = measure_box(rim)
        radius = measure_radius(rim, box)
        thickness = rim_thickness(rim, box)
    except (SystemExit, ValueError, IndexError):
        # 没有亮色描边的卡：按裁切框画标准圆角，照样能把方块底削干净
        box = fallback
        radius = min(w, h) * 0.14
        thickness = 0
    return render(box, radius, thickness)


def _trim_to_card(rgb: np.ndarray, tol: float = 48.0,
                  max_shrink: float = 0.18,
                  frac: float = 0.5) -> tuple[int, int, int, int] | None:
    """把控件树框里多带的那圈壁纸/桌面削掉，收敛到卡片本体。

    控件树给的框是小部件框，常比卡片本体大一圈（小部件内边距）。直接按框
    裁，那圈壁纸会被烤进 alpha 内侧 —— defringe 只改 RGB 不动 alpha，救不了
    不透明的壁纸。这里用「四角中位色 = 背景」做颜色键，然后**逐行 / 逐列**
    统计背景占比：卡片本体压着的行几乎全非背景，纯壁纸的行接近全背景，
    从四条边往里收到第一行「过半不是背景」为止。

    为什么按行列比例而不是逐像素洪泛：卡片顶上常探出个吉祥物 / 装饰
    （白色机器人头），逐像素连通域会把外接框撑回原样；按比例统计时它只占
    那一行的一小截，过不了 50% 的线，不影响收敛。

    返回 None 表示不可信（框本来就紧 / 背景与卡片同色 / 削得太多），
    调用方沿用原框。
    """
    h, w, _ = rgb.shape
    if h < 32 or w < 32:
        return None
    # 桌面轮播的下一张卡常在右侧/底部露出橙色，四角并非同一种背景。
    # 用中段多数行列共同出现的边界定位主卡，避开文字和局部插画。
    dx = np.median(np.abs(np.diff(rgb[h//4:3*h//4], axis=1)).max(axis=2), axis=0)
    dy = np.median(np.abs(np.diff(rgb[:, w//4:3*w//4], axis=0)).max(axis=2), axis=1)
    xs = np.flatnonzero(dx[int(w*.82):] > 16) + int(w*.82)
    ys = np.flatnonzero(dy[int(h*.82):] > 16) + int(h*.82)
    if len(xs) or len(ys):
        right = max(int(w*.82), int(xs[0]) - 1) if len(xs) else w
        bottom = max(int(h*.82), int(ys[0]) - 1) if len(ys) else h
        return (0, 0, right, bottom)
    k = max(2, min(8, min(h, w) // 20))
    corners = np.concatenate([
        rgb[:k, :k].reshape(-1, 3), rgb[:k, -k:].reshape(-1, 3),
        rgb[-k:, :k].reshape(-1, 3), rgb[-k:, -k:].reshape(-1, 3)])
    ref = np.median(corners, axis=0)
    bg = np.abs(rgb - ref).max(axis=2) <= tol
    if bg.mean() > 0.9:                    # 整块都是背景色，别乱削
        return None

    def first_inside(profile: np.ndarray) -> int | None:
        idx = np.nonzero(profile < frac)[0]
        return int(idx[0]) if len(idx) else None

    def last_inside(profile: np.ndarray) -> int | None:
        idx = np.nonzero(profile < frac)[0]
        return int(idx[-1]) + 1 if len(idx) else None

    rows, cols = bg.mean(axis=1), bg.mean(axis=0)
    y0, y1 = first_inside(rows), last_inside(rows)
    x0, x1 = first_inside(cols), last_inside(cols)
    if None in (x0, y0, x1, y1):
        return None
    if x1 - x0 < w * 0.5 or y1 - y0 < h * 0.5:
        return None
    shrink = max(x0, y0, w - x1, h - y1) / float(min(w, h))
    if shrink > max_shrink:                # 削掉太多，多半是背景判断错了
        return None
    return (int(x0), int(y0), int(x1), int(y1))


def cutout_png(png: bytes, box: tuple[int, int, int, int] | None = None,
               out_size: int = OUT_SIZE) -> bytes:
    """后端入口：整屏 PNG → 裁出卡片区 → 抠成透明圆角 PNG（返回 bytes）。

    `box` 是控件树里量到的**卡片本体紧框** (left, top, right, bottom)。
    传了就按它直接画圆角（不猜描边）—— 这是最可靠的路径：框来自 uiautomator
    的实测 bounds，比任何像素算法都准；淡色卡片（如重要日提醒的白底卡）没有
    那道亮色描边，靠 top-hat 会认不出而留一整块不透明，反而更脏。
    """
    import io

    im = Image.open(io.BytesIO(png)).convert("RGB")
    if box is not None:
        x1, y1, x2, y2 = box
        # 直接裁到紧框，不留呼吸：几何画圆角不需要描边，留边反而把桌面壁纸
        # 也带进图里
        im = im.crop((max(0, x1), max(0, y1),
                      min(im.width, x2), min(im.height, y2)))
        rgb = np.asarray(im).astype(np.float32)
        # 控件树的框是小部件框，常比卡片本体大一圈（小部件内边距）。再按四角
        # 背景色收敛一次，否则那圈壁纸会被当成卡片内容画进 alpha 内侧。
        tight = _trim_to_card(rgb)
        if tight is not None:
            tx0, ty0, tx1, ty1 = tight
            rgb = rgb[ty0:ty1, tx0:tx1]
        h, w, _ = rgb.shape
        art = _render_boxed(rgb, (0, 0, w, h), min(w, h) * 0.14, 0, out_size)
    else:
        rgb = np.asarray(im).astype(np.float32)
        art = cutout_rgb(rgb, out_size=out_size)
    buf = io.BytesIO()
    art.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _render_boxed(rgb: np.ndarray, box: tuple[int, int, int, int],
                  radius: float, thickness: int, out_size: int) -> Image.Image:
    """按给定框画圆角 alpha，不做任何描边识别。"""
    inset = min(thickness + 1, max(1, min(box[2] - box[0], box[3] - box[1]) // 8))
    left, top = box[0] + inset, box[1] + inset
    right, bottom = box[2] - inset, box[3] - inset
    if right - left < 8 or bottom - top < 8:
        return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    flat = rgb[top:bottom, left:right]
    r = max(2.0, radius - inset)
    side = max(flat.shape[0], flat.shape[1])
    pad_v, pad_h = side - flat.shape[0], side - flat.shape[1]
    # 非正方卡片不能复制边缘填满：这会把桌面背景烤入底部和右侧。
    from PIL import ImageDraw
    fh, fw = flat.shape[:2]
    flat = np.pad(flat, ((0, pad_v), (0, pad_h), (0, 0)), mode="constant")
    alpha = Image.new("L", (side * SS, side * SS), 0)
    ImageDraw.Draw(alpha).rounded_rectangle((0, 0, fw * SS - 1, fh * SS - 1),
                                           radius=r * SS, fill=255)
    mask = np.asarray(alpha.resize((side, side), Image.Resampling.LANCZOS)) / 255.0
    out_rgb = Image.fromarray(np.clip(flat, 0, 255).astype(np.uint8), "RGB")
    out_a = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8), "L")
    big = side * SS
    out_rgb = out_rgb.resize((big, big), Image.LANCZOS).resize((out_size, out_size), Image.LANCZOS)
    out_a = out_a.resize((big, big), Image.LANCZOS).resize((out_size, out_size), Image.LANCZOS)
    result = out_rgb.convert("RGBA")
    result.putalpha(out_a)
    return defringe_rgba(result)


def process(src: Path, probe: bool = False) -> Image.Image:
    rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    h, w, _ = rgb.shape
    result = cutout_rgb(rgb)

    if probe:
        rim = rim_mask(rgb)
        box = measure_box(rim)
        radius = measure_radius(rim, box)
        thickness = rim_thickness(rim, box)
        inset = min(thickness + 1, max(1, min(box[2] - box[0], box[3] - box[1]) // 8))
        print(f"[probe] {src.name}: 源 {w}x{h}")
        print(f"        描边外接框 {box} → {box[2]-box[0]}x{box[3]-box[1]}")
        print(f"        圆角半径 ≈ {radius:.1f}px"
              f"（占边长 {radius / max(1, box[2] - box[0]):.1%}）")
        print(f"        描边厚度 {thickness}px → 内缩 {inset}px，产物 {OUT_SIZE}x{OUT_SIZE}")
    return result


def _parse_box(text: str) -> tuple[int, int, int, int]:
    """把 `--box 30,885,1178,1120` 解析成 (left, top, right, bottom)。"""
    parts = [p for p in text.replace("，", ",").split(",") if p.strip()]
    if len(parts) != 4:
        raise SystemExit("--box 需要四个整数：left,top,right,bottom")
    try:
        x1, y1, x2, y2 = (int(float(p)) for p in parts)
    except ValueError as exc:
        raise SystemExit(f"--box 解析失败：{exc}") from exc
    if x2 <= x1 or y2 <= y1:
        raise SystemExit("--box 的 right/bottom 必须大于 left/top")
    return (x1, y1, x2, y2)


def run_offline(src: Path, out_name: str, box) -> None:
    """离线抠一张**已存在的截图**，全程不碰手机、不出卡。

    这正是「不出卡也能抠图」的用法：手上只有一张整屏截图（锁屏/桌面都行）
    时，量出卡片本体的紧框交给 cutout_png，得到和真机采集完全一致的
    512x512 透明圆角 PNG。不传 box 就只能走描边识别，整屏截图认不出，
    会得到一张把整个屏幕缩成方块的废图 —— 所以这里显式要求 box。
    """
    png = src.read_bytes()
    x1, y1, x2, y2 = box
    ratio = (x2 - x1) / max(1, y2 - y1)
    if not 0.75 <= ratio <= 1.33:
        # _render_boxed 会把非正方的裁切补成正方（用边缘像素填充），框越扁
        # 补出来的死区越大。桌面智慧建议的卡片本体是 486x486 的正方，锁屏
        # 那种「一条横卡」补完上下会各留一大块底色，提醒一句别当成 bug。
        print(f"提示：--box 是 {x2 - x1}x{y2 - y1}（{ratio:.2f}:1），不是正方；"
              f"产物会补成 512x512，短边那侧会有一片卡片底色")
    art = Image.open(io.BytesIO(cutout_png(png, box=box)))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dst = OUT_DIR / f"{out_name}.png"
    art.save(dst, optimize=True)
    print(f"{src.name} → {dst.relative_to(ROOT)}  {art.width}x{art.height}  "
          f"{dst.stat().st_size / 1024:.1f} KB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="只分析，不写文件")
    ap.add_argument("--src", type=Path, default=None,
                    help="离线抠一张已有截图（不跑设备、不出卡）")
    ap.add_argument("--box", default=None,
                    help="卡片紧框 left,top,right,bottom（配合 --src，整屏截图必需）")
    ap.add_argument("--out", default=None,
                    help="产物名（不含 .png），写进 web-src/public/cards/")
    args = ap.parse_args()

    if args.src is not None:
        if not args.src.is_file():
            raise SystemExit(f"找不到源图：{args.src}")
        if not args.box:
            raise SystemExit("离线抠整屏截图必须给 --box；不带 box 的描边识别只适用于"
                             "已经裁到卡片附近的紧图")
        if not args.out:
            raise SystemExit("--src 需要配合 --out 指定产物名")
        run_offline(args.src, args.out, _parse_box(args.box))
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for stem, out_name in JOBS.items():
        src = next(SRC_DIR.glob(f"{stem}.*"), None)
        if src is None:
            print(f"跳过 {stem}：{SRC_DIR} 里找不到源图")
            continue
        img = process(src, probe=args.probe)
        if args.probe:
            continue
        dst = OUT_DIR / f"{out_name}.png"
        img.save(dst, optimize=True)
        print(f"{src.name} → {dst.relative_to(ROOT)}  {img.width}x{img.height}  "
              f"{dst.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
