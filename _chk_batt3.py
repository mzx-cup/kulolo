"""临时：核验三张电量卡 battery_{zh,en,ar}.png 的像素质量。"""
import sys
sys.path.insert(0, r"D:\代码\phone-remote")
import numpy as np
from PIL import Image

for lang in ("zh", "en", "ar"):
    p = rf"D:\代码\phone-remote\web-src\public\cards\battery_{lang}.png"
    im = Image.open(p)
    arr = np.asarray(im.convert("RGBA")).astype(np.int16)
    r, g, b, a = arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3]
    solid = a > 200
    white = (r > 230) & (g > 230) & (b > 230) & solid
    orange = (r > 200) & (g > 90) & (g < 190) & (b < 120) & solid
    dark = (r < 100) & (g < 100) & (b < 100) & solid
    ys = np.where(solid.any(axis=1))[0]
    xs = np.where(solid.any(axis=0))[0]
    print(f"{lang}: size={im.size} alpha255={int((a==255).sum())} opaque_bbox=({int(xs[0])},{int(ys[0])},{int(xs[-1])},{int(ys[-1])}) "
          f"white={round(float(white.sum())/max(1,solid.sum()),3)} orange={int(orange.sum())} dark={int(dark.sum())}")

# 两两差异（三种语言文字应不同）
imgs = {}
for lang in ("zh", "en", "ar"):
    a = np.asarray(Image.open(rf"D:\代码\phone-remote\web-src\public\cards\battery_{lang}.png").convert("L")).astype(np.int16)
    imgs[lang] = a
for pair in (("zh", "en"), ("zh", "ar"), ("en", "ar")):
    d = np.abs(imgs[pair[0]] - imgs[pair[1]]).mean()
    print(f"diff {pair[0]}-{pair[1]} = {d:.1f}")
