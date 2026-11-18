"""核验卡面内容是否被裁掉/填掉：把图下采样成色类网格 + 边缘强度图（文本可读）。
对比【备份原图裁到卡体】 vs 【修复后图】，看文字/清真寺细节是否丢失。
"""
from __future__ import annotations
import numpy as np
from PIL import Image

WORSHIP = r"D:\代码\phone-remote\web-src\public\cards"
BAK = r"D:\代码\phone-remote\_worship_bak"

def cat(r, g, b, a):
    if a < 40:
        return "."          # 透明
    if r > g + 25 and r > b + 25 and abs(g - b) < 15 and (r + g + b) / 3 < 145:
        return "R"          # 暗红背景（污染）
    if r > 235 and g > 235 and b > 230:
        return "W"          # 白/奶油（文字、按钮）
    if b > r and g > r:     # 青绿
        return "T"
    if r > b + 20 and g > b + 10:  # 暖沙/黄
        return "S"
    if (r + g + b) / 3 < 60:
        return "D"          # 暗（清真寺阴影/深色文字）
    return "o"

def grid(path, N=18):
    im = Image.open(path).convert("RGBA")
    a = np.asarray(im).astype(int)
    h, w = a.shape[:2]
    ch, cw = h // N, w // N
    cats, edges = [], []
    for i in range(N):
        rowc, rowe = "", ""
        for j in range(N):
            blk = a[i*ch:(i+1)*ch, j*cw:(j+1)*cw]
            if blk.size == 0:
                rowc += "?"; rowe += " "; continue
            # 色类 = 该块的多数类
            from collections import Counter
            cnt = Counter(cat(*px) for px in blk.reshape(-1, 4))
            rowc += cnt.most_common(1)[0][0]
            # 边缘强度 = 块内亮度标准差（文字/细节会拉高标准差）
            lum = blk[..., :3].mean(axis=2)
            sd = float(lum.std())
            rowe += " .:-=+*#%@"[min(9, int(sd / 6))]
        cats.append(rowc); edges.append(rowe)
    return cats, edges

def show(title, path, N=18):
    cats, edges = grid(path, N)
    print(f"\n=== {title} ===")
    print("色类图 (.=透明 R=暗红污染 W=白/文字 T=青绿 S=暖沙 D=深色 o=其它):")
    for r in cats:
        print("  " + r)
    print("边缘图 (空=平坦 .=低 @=高，文字/细节=高强度):")
    for r in edges:
        print("  " + r)

for name in ["zh", "en", "ar"]:
    show(f"修复后 {name}", rf"{WORSHIP}\worship_mode_{name}.png")
    show(f"备份原图 {name}", rf"{BAK}\worship_mode_{name}.png")
