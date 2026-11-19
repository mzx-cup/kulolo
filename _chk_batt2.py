"""临时：像素分析 battery_zh.png，判断卡面是否裁对（模型读不了图）。"""
import sys
sys.path.insert(0, r"D:\代码\phone-remote")
import numpy as np
from PIL import Image

p = r"D:\代码\phone-remote\web-src\public\cards\battery_zh.png"
im = Image.open(p)
print("size:", im.size, "mode:", im.mode)
arr = np.asarray(im.convert("RGBA")).astype(np.int16)
r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]

# alpha 直方图
print("alpha bins:", {k: int((a == k).sum()) for k in (0, 128, 255)})
print("alpha==255 count:", int((a == 255).sum()), "/", a.size)

# 不透明区域的 bbox
opaque = a > 200
ys = np.where(opaque.any(axis=1))[0]
xs = np.where(opaque.any(axis=0))[0]
print("opaque bbox: x", (int(xs[0]), int(xs[-1])), "y", (int(ys[0]), int(ys[-1])))

# 白底占比（不透明区域里）
solid = opaque
white = (r > 230) & (g > 230) & (b > 230) & solid
print("white ratio in solid:", round(float(white.sum()) / max(1, solid.sum()), 3))

# 橙色像素（省电模式按钮/圆环，R>>G>B）
orange = (r > 200) & (g > 90) & (g < 190) & (b < 120) & solid
print("orange pixels:", int(orange.sum()))
if orange.sum():
    oy, ox = np.where(orange)
    print("  orange bbox: x", (int(ox.min()), int(ox.max())), "y", (int(oy.min()), int(oy.max())))

# 深色文字像素
dark = (r < 100) & (g < 100) & (b < 100) & solid
print("dark text pixels:", int(dark.sum()))

# 5x5 网格中心采样
for i in range(5):
    y = int(ys[0] + (ys[-1] - ys[0]) * (i + 0.5) / 5)
    row = []
    for j in range(5):
        x = int(xs[0] + (xs[-1] - xs[0]) * (j + 0.5) / 5)
        row.append(tuple(int(c) for c in (r[y, x], g[y, x], b[y, x], a[y, x])))
    print(f"  row{i}:", row)
