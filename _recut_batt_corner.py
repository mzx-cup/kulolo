"""临时：直接观察原图四角区域的 alpha/RGB/亮度，定圆角真相。"""
import numpy as np
from PIL import Image

src = r"D:\代码\phone-remote\web-src\public\cards\battery_zh.png"
im = Image.open(src)
print("mode:", im.mode, "size:", im.size)
a = np.asarray(im.convert("RGBA")).astype(np.int32)
al = a[..., 3]
rgb = a[..., :3]
lum = rgb.mean(axis=2)
print("alpha corners 2x2:", al[0,0], al[0,511], al[511,0], al[511,511])
print("alpha>0 fraction:", float((al>128).mean()))
# 角区亮度/透明度 ASCII（20..100 行列，缩到 32x32）：' '=白 '# '=暗 '?'=透明
print("top-left 20..100 luminance map (32x32), space=white >=200, .=120-200, #=<120, X=alpha<128:")
for yy in range(32):
    line = ""
    for xx in range(32):
        y = 20 + int(yy * 80 / 32); x = 20 + int(xx * 80 / 32)
        if al[y, x] < 128: line += "X"
        else:
            v = lum[y, x]
            line += " " if v >= 200 else ("." if v >= 120 else "#")
    print("   " + line)
print("bottom-left 412..492 map:")
for yy in range(32):
    line = ""
    for xx in range(32):
        y = 412 + int(yy * 80 / 32); x = 20 + int(xx * 80 / 32)
        if al[y, x] < 128: line += "X"
        else:
            v = lum[y, x]
            line += " " if v >= 200 else ("." if v >= 120 else "#")
    print("   " + line)
# 行白占比（卡宽 28..484 内、非透明、lum>200）top 和 bottom 区域
def rowf(y):
    seg = slice(28, 484)
    m = (al[y, seg] > 128) & (lum[y, seg] > 200)
    return round(float(m.mean()), 2)
print("top rows frac:", [(y, rowf(y)) for y in range(28, 60, 2)])
print("bot rows frac:", [(y, rowf(y)) for y in range(452, 486, 2)])
# 原图 alpha=0 区域的 RGB 值分布
zero = al < 128
print("alpha<128 px:", int(zero.sum()), " their RGB mean:", rgb[zero].mean(axis=0).round(1).tolist() if zero.any() else None)
