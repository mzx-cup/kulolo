# -*- coding: utf-8 -*-
"""把「壁纸被烤进 alpha 内侧」的卡片实拍图修干净。

背景
----
入库链路（main.py:_confirm_impl -> make_card_art.cutout_png）曾经按控件树给的
小部件框直接裁切，框比卡片本体大一圈，于是桌面壁纸被当成卡片内容画进了圆角
内侧 —— 那不是「描边」问题，defringe_rgba 只改 RGB 不动 alpha，救不了不透明
壁纸。2026-12 起 cutout_png 内部已用 _trim_to_card 把框收敛到卡片真实边缘，
新拍的图不会再脏。

但**修之前已经落盘**的归档实拍图（%APPDATA%/phone-remote/cards/*.png）壁纸已经
在不透明像素里了，对成品再 trim 只能救回一部分。这个脚本按「色键 + 与四边连通
的连通域」把外圈壁纸整块剔掉，再补顶部被截掉的边、最近邻填色、重画圆角，
输出 512x512。

用法
----
    python tools/repair_card_shot.py storage_saving_video@1647125633004405.png
    python tools/repair_card_shot.py --all          # 卡片库里所有实拍图
    python tools/repair_card_shot.py xxx.png --dry  # 只报告不写回

原图会先备份成 *.png.bak（已存在则不覆盖），可以反复跑。
"""
from __future__ import annotations

import argparse
import io
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import make_card_art as mca            # noqa: E402  复用 _nearest_fill / _render_boxed
import app.infra.runtime_paths as runtime_paths                   # noqa: E402


def cards_dir() -> Path:
    return runtime_paths.state_dir() / "cards"


def wallpaper_mask(rgba: np.ndarray, key: int = 22) -> np.ndarray:
    """蓝灰壁纸的色键掩码（只保留与四边连通的那一圈）。

    这张卡的四角里左上是白卡片，所以「四角中位色当背景」在这批图上不成立
    （_trim_to_card 用的正是那套，对成品图会收敛失败）。改用 B - R >= key：
    XOS 桌面壁纸是蓝灰调，卡片是白底蓝插图，两者的 B-R 差了 30 以上，比亮度
    阈值稳。
    """
    rgb = rgba[:, :, :3].astype(np.int16)
    bluish = (rgb[:, :, 2] - rgb[:, :, 0]) >= key
    lab, n = ndimage.label(bluish, structure=np.ones((3, 3), bool))
    if n == 0:
        return np.zeros(bluish.shape, bool)
    edge = set(np.unique(np.concatenate(
        [lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    return np.isin(lab, list(edge)) if edge else np.zeros(bluish.shape, bool)


def repair(rgba: np.ndarray) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """返回 (修好的 512x512 RGBA, 源图里量到的卡片 bbox)。"""
    if rgba.shape[2] == 3:
        rgba = np.dstack([rgba, np.full(rgba.shape[:2], 255, np.uint8)])
    al = rgba[:, :, 3]
    outer = wallpaper_mask(rgba)
    keep = (al > 0) & ~outer

    lab, n = ndimage.label(keep, structure=np.ones((3, 3), bool))
    if n == 0:
        raise SystemExit("没找到卡片本体：整张图都被判成背景")
    sizes = ndimage.sum(keep, lab, range(1, n + 1))
    card = lab == (int(np.argmax(sizes)) + 1)
    ys, xs = np.nonzero(card)
    x0, y0 = int(xs.min()), int(ys.min())
    x1, y1 = int(xs.max()) + 1, int(ys.max()) + 1
    w, h = x1 - x0, y1 - y0

    # 这批归档图的卡片顶边被截掉了 (w-h) 像素（截屏时窗口圆角切掉），
    # 直接正方化会把卡片压扁 —— 往上补一块同色，再整体缩。
    pad_top = max(0, w - h)
    side = max(w, h + pad_top)
    canvas = np.zeros((side, side, 4), np.uint8)
    canvas[pad_top:pad_top + h, :w] = rgba[y0:y1, x0:x1]
    canvas[:pad_top, :w, :3] = canvas[pad_top:pad_top + 1, :w, :3]
    canvas[:pad_top, :w, 3] = 255

    valid = canvas[:, :, 3] > 0
    est = mca._nearest_fill(canvas[:, :, :3].astype(np.float64), valid, max_iter=200)
    art = mca._render_boxed(np.clip(est, 0, 255).astype(np.uint8),
                            (0, 0, side, side), side * 0.14, 0, mca.OUT_SIZE)
    return art, (x0, y0, x1, y1)


def repair_file(path: Path, dry: bool, force: bool = False) -> bool:
    im = Image.open(path).convert("RGBA")
    art, box = repair(np.asarray(im))
    if dry:
        print(f"  {path.name}: bbox={box} -> 会重写（未写）")
        return True
    bak = path.with_suffix(path.suffix + ".bak")
    if bak.exists() and not force:
        # 已经修过一轮了。再跑一次会二次重采样（图更糊），所以默认跳过；
        # 确实要重来时加 --force（.bak 是修复前的原图，不会被覆盖）。
        print(f"  {path.name}: 已修过（有 .bak），跳过")
        return False
    if not bak.exists():
        shutil.copy2(path, bak)
    buf = io.BytesIO()
    art.save(buf, format="PNG", optimize=True)
    tmp = path.with_suffix(".png.tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(path)
    print(f"  {path.name}: bbox={box} -> {path.stat().st_size} B")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="修复带壁纸圈的卡片实拍图")
    ap.add_argument("names", nargs="*", help="卡片库文件名，如 storage_saving_video@1647125633004405.png")
    ap.add_argument("--all", action="store_true", help="处理卡片库里所有实拍图")
    ap.add_argument("--dry", action="store_true", help="只报告，不写回")
    ap.add_argument("--force", action="store_true", help="已修过（有 .bak）也重来")
    a = ap.parse_args()

    d = cards_dir()
    if a.all:
        files = sorted(p for p in d.glob("*.png"))
    else:
        if not a.names:
            ap.error("要么给文件名，要么 --all")
        files = [d / n for n in a.names]
    if not files:
        print(f"卡片库为空：{d}")
        return 1
    print(f"卡片库 {d}，共 {len(files)} 张")
    ok = 0
    for p in files:
        if not p.is_file():
            print(f"  跳过（不存在）：{p.name}")
            continue
        try:
            repair_file(p, a.dry, a.force)
            ok += 1
        except Exception as e:            # noqa: BLE001 — 单张失败不该中断整批
            print(f"  {p.name}: 失败 {e}")
    print(f"完成 {ok}/{len(files)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
