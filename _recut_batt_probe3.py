"""临时：md5 分组原始帧 + 用整图 MAE 确定三语 PNG 各自来源帧与裁切框。"""
import glob, hashlib, os
import numpy as np
from PIL import Image

TMP = r"D:\代码\.dsh-tmp"
CARDS = r"D:\代码\phone-remote\web-src\public\cards"

print("== md5 分组 ==")
groups = {}
for f in sorted(glob.glob(os.path.join(TMP, "*batt*.png"))) + [os.path.join(TMP, x) for x in ("_try.png", "_bcard_raw.png", "_base_card.png", "_bcard.png")]:
    if not os.path.exists(f): continue
    h = hashlib.md5(open(f, "rb").read()).hexdigest()[:10]
    groups.setdefault(h, []).append(os.path.basename(f))
for h, names in groups.items():
    print(h, len(names), names[:12])

print()
print("== MAE 匹配：原始帧候选裁切 vs 现有三语 PNG ==")
cur = {}
for lang in ("zh", "en", "ar"):
    im = Image.open(os.path.join(CARDS, f"battery_{lang}.png")).convert("RGBA")
    bg = Image.new("RGBA", im.size, (13, 13, 13, 255))  # 暗背景垫底近似原暗环
    cur[lang] = np.asarray(Image.alpha_composite(bg, im).convert("RGB").resize((256, 256), Image.LANCZOS)).astype(np.float32)

def mae(a, b): return float(np.abs(a - b).mean())

for h, names in groups.items():
    f = os.path.join(TMP, names[0])
    im = Image.open(f).convert("RGB")
    W, H = im.size
    boxes = []
    if W == 1208:  # X6766
        boxes = [("v1FIXED", (639, 542, 1124, 1027))]
    elif W == 1080:  # LK7k
        boxes = [("v3BOX", (546, 195, 1032, 681)), ("card?", (574, 223, 1004, 653))]
    else:
        continue
    for bname, box in boxes:
        crop = im.crop(box).resize((256, 256), Image.LANCZOS)
        a = np.asarray(crop).astype(np.float32)
        scores = {lang: round(mae(a, cur[lang]), 2) for lang in cur}
        best = min(scores, key=scores.get)
        print(f"{names[0]} ({W}x{H}) box={bname}{box}: MAE={scores} best={best}")
