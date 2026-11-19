"""临时：ASCII 预览电量卡图内容（模型看不了图，用字符画代替）。"""
import numpy as np
from PIL import Image

RAMP = "@%#*+=-:. "   # 暗→亮

def ascii_art(im, cols=76, label=""):
    im = im.convert("RGBA")
    w, h = im.size
    rows = max(1, int(cols * h / w * 0.5))
    small = im.resize((cols, rows), Image.LANCZOS)
    a = np.asarray(small).astype(np.float32)
    rgb, al = a[..., :3], a[..., 3]
    lum = rgb.mean(axis=2)
    print(f"--- {label} ({w}x{h}) ---")
    # 透明区显示空格；不透明按亮度映射
    chars = []
    for y in range(rows):
        line = ""
        for x in range(cols):
            if al[y, x] < 60:
                line += " "
            else:
                idx = int(np.clip(lum[y, x] / 255 * (len(RAMP) - 1), 0, len(RAMP) - 1))
                line += RAMP[len(RAMP) - 1 - idx] if False else RAMP[idx]
        chars.append(line)
    print("\n".join(chars))
    # 统计
    m = al > 128
    if m.any():
        lum2 = a[..., :3][m].mean(axis=1)
        print(f"[stats] opaque={m.mean():.2%} white(>235)={(lum2>235).mean():.2%} "
              f"mid={( (lum2>150)&(lum2<=235)).mean():.2%} dark(<=150)={(lum2<=150).mean():.2%}")

CARDS = r"D:\代码\phone-remote\web-src\public\cards"
TMP = r"D:\代码\.dsh-tmp"

for lang in ("zh",):
    ascii_art(Image.open(rf"{CARDS}\battery_{lang}.png"), label=f"current battery_{lang}")

im = Image.open(rf"{TMP}\_base_card.png").convert("RGB")
ascii_art(im.crop((638, 541, 1124, 1027)).convert("RGBA"), label="raw _base_card card crop (638,541)-(1124,1027)")
