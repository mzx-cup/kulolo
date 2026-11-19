"""临时：全裁切区 MAE（486->512 vs 现有 512 全图）+ 帧间两两差异，定源帧。"""
import glob, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

cur = {}
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGBA")
    bg = Image.new("RGBA", im.size, (30, 30, 30, 255))
    cur[lang] = np.asarray(Image.alpha_composite(bg, im).convert("RGB").resize((160, 160), Image.LANCZOS)).astype(np.float32)

def crop_arr(im, box):
    return np.asarray(im.crop(box).resize((160, 160), Image.LANCZOS)).astype(np.float32)

results = []
frames = {}
for f in sorted(glob.glob(os.path.join(TMP, "_lk7k_batt_s*.png"))) + [os.path.join(TMP, x) for x in ("_bcard.png", "_batt2_s3.png", "_batt3_s3.png", "_batt4_s2.png")]:
    im = Image.open(f).convert("RGB")
    W, H = im.size
    box = (546, 195, 1032, 681) if W == 1080 else (639, 542, 1124, 1027)
    a = crop_arr(im, box)
    frames[os.path.basename(f)] = a
    scores = {lang: float(np.abs(a - cur[lang]).mean()) for lang in cur}
    best = min(scores, key=scores.get)
    results.append((scores[best], best, os.path.basename(f), {k: round(v, 2) for k, v in scores.items()}))

results.sort()
for sc, best, name, scores in results:
    print(f"MAE={sc:6.2f} -> {best} | {name} {scores}")

print()
print("== _lk7k 组A 帧间差异（s0 vs s3/s6/s9 全裁切） ==")
base = frames["_lk7k_batt_s0.png"]
for n in ("_lk7k_batt_s3.png", "_lk7k_batt_s6.png", "_lk7k_batt_s9.png"):
    print(n, round(float(np.abs(base - frames[n]).mean()), 2))
