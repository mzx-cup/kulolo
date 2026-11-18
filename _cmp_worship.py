"""生成并排对比图：左=备份原图(带暗红背景)  中=修复后  右=修复后垫洋红底(暴露残留)。
下方放标题文字区放大，验证「启用礼拜模式」等文字完整。
"""
from __future__ import annotations
import numpy as np
from PIL import Image, ImageDraw

WORSHIP = r"D:\代码\phone-remote\web-src\public\cards"
BAK = r"D:\代码\phone-remote\_worship_bak"
OUT = r"D:\代码\.dsh-tmp\_worship_compare.png"

S = 300  # 每格展示尺寸
GAP = 16
MARGIN = 24
LABEL_H = 34

def load(path):
    return Image.open(path).convert("RGBA")

def on_bg(im, bg):
    c = Image.new("RGBA", im.size, bg)
    c.alpha_composite(im)
    return c.convert("RGB")

def fit(im, size=S):
    return im.resize((size, size), Image.LANCZOS)

rows = []
for name in ["zh", "en", "ar"]:
    bak = load(rf"{BAK}\worship_mode_{name}.png")
    fix = load(rf"{WORSHIP}\worship_mode_{name}.png")
    # 备份垫浅灰(看得到红底)、修复垫洋红(暴露任何残留)、修复垫白
    cells = [
        ("原图(灰底)", fit(on_bg(bak, (200, 200, 200, 255)))),
        ("修复后(洋红)", fit(on_bg(fix, (255, 0, 255, 255)))),
        ("修复后(白底)", fit(on_bg(fix, (255, 255, 255, 255)))),
    ]
    rows.append((name, cells))

# 标题文字区放大（顶部约 1/3）
zooms = []
for name in ["zh", "en", "ar"]:
    fix = load(rf"{WORSHIP}\worship_mode_{name}.png")
    w, h = fix.size
    top = fix.crop((int(w*0.12), int(h*0.08), int(w*0.88), int(h*0.32)))
    zooms.append((name, on_bg(top.resize((S*2, int(S*0.62)), Image.LANCZOS), (255, 255, 255, 255)).convert("RGB")))

W = MARGIN*2 + 3*S + 2*GAP
H = MARGIN*2 + len(rows)*(LABEL_H + S + GAP) + 10 + len(zooms)*(LABEL_H + int(S*0.62) + GAP)
canvas = Image.new("RGB", (W, H), (32, 32, 36))
d = ImageDraw.Draw(canvas)

y = MARGIN
for name, cells in rows:
    d.text((MARGIN, y), f"worship_mode_{name}  —  左:原图(灰底,看红污染)  中:修复后(洋红底,应无残留)  右:修复后(白底)", fill=(255, 255, 255))
    y += LABEL_H
    x = MARGIN
    for _, c in cells:
        canvas.paste(c, (x, y))
        x += S + GAP
    y += S + GAP

y += 10
d.text((MARGIN, y), "文字区放大（验证标题文字完整、未被裁切）", fill=(255, 255, 120))
y += LABEL_H
for name, z in zooms:
    d.text((MARGIN, y), f"{name} 标题区", fill=(180, 220, 255))
    y += LABEL_H
    canvas.paste(z, (MARGIN, y))
    y += int(S*0.62) + GAP

canvas.save(OUT)
print("saved", OUT, canvas.size)
