"""把开屏精灵图（Codi）烘焙成 dock 用的 2x 素材，避免运行时非整数缩放。

源图 web-src/public/miyu-update.png 是 1536x624（8 列 x 3 行，帧 192x208），
但每行实际帧数不同：第 0 行 6 帧、第 1 行 4 帧、第 2 行 5 帧。
旧 CSS 一律 steps(8)，于是每圈都有 2~4 帧空白 —— 小人周期性消失，就是「一直在闪」。

弹窗小人用原图 + background-size 768x312（正好 0.5 倍，整数比），不用烘焙；
dock 小人原来是 0.375 倍（576/1536），每帧都在做非整数重采样，边缘发虚抖动，
这里按 2x 目标（1152x468）一次性烘焙，前端按 576x234 显示，缩放比恒为整数。
"""
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'web-src' / 'public' / 'miyu-update.png'
TARGETS = {
    'miyu-update-dock.png': (1152, 468),   # 2x 于 CSS 的 576x234，帧 144x156
}


def frame_counts(image, columns=8, rows=3):
    width, height = image.size
    cell_w, cell_h = width // columns, height // rows
    alpha = image.getchannel('A')
    counts = []
    for row in range(rows):
        used = 0
        for col in range(columns):
            box = (col * cell_w, row * cell_h, (col + 1) * cell_w, (row + 1) * cell_h)
            if alpha.crop(box).getbbox():
                used = col + 1
        counts.append(used)
    return counts


def main():
    image = Image.open(SRC).convert('RGBA')
    print('source', image.size, 'frames per row', frame_counts(image))
    for name, size in TARGETS.items():
        out = image.resize(size, Image.LANCZOS)
        path = SRC.parent / name
        out.save(path, optimize=True)
        print('wrote', path.name, out.size, path.stat().st_size)


if __name__ == '__main__':
    main()