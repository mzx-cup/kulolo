"""生成安装向导用的两套图片（左栏大图 + 右上角小图）。

为什么要有这个脚本
--------------------------------------------------
Inno 的默认向导是灰蓝色的通用模板，跟本项目的粉色图标完全不搭。
`WizardImageFile` / `WizardSmallImageFile` 支持多分辨率（按 DPI 自动挑），
这里直接从 `assets/app.png` 生成 1x / 2x 两套 PNG：

    wizard-big.png     164x314   左栏（欢迎页 / 完成页）
    wizard-big@2x.png  328x628   200% 缩放时用
    wizard-small.png     55x55   普通页右上角
    wizard-small@2x.png 110x110

改配色就改下面几个常量然后重跑：

    python installer/make_wizard_art.py

产物是提交进版本库的，装 Inno 的人不需要装 Pillow。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
OUT = Path(__file__).resolve().parent

# 图标本身就是浅粉底 + 深梅色图案，这里沿用同一套色
BG_TOP = (255, 249, 252)
BG_BOTTOM = (255, 213, 234)
TITLE = (122, 53, 84)
SUBTITLE = (176, 106, 134)
FOOTER = (198, 158, 178)
ACCENT = (255, 137, 186)

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def _gradient(size: tuple[int, int]) -> Image.Image:
    w, h = size
    im = Image.new("RGB", size)
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line(
            [(0, y), (w, y)],
            fill=tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)),
        )
    return im


def _centered(d: ImageDraw.ImageDraw, y: int, text: str, font, fill, w: int) -> None:
    left, top, right, bottom = d.textbbox((0, 0), text, font=font)
    d.text(((w - (right - left)) / 2 - left, y), text, font=font, fill=fill)


def build_big(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    im = _gradient((w, h)).convert("RGBA")
    d = ImageDraw.Draw(im)

    # 图标后面垫一层柔光，免得图标边缘跟渐变直接撞色
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    r = 76 * scale
    cy = 104 * scale
    gd.ellipse([w // 2 - r, cy - r, w // 2 + r, cy + r], fill=(255, 255, 255, 105))
    im = Image.alpha_composite(im, glow)
    d = ImageDraw.Draw(im)

    icon = Image.open(ASSETS / "app.png").convert("RGBA")
    icon_size = 112 * scale
    icon = icon.resize((icon_size, icon_size), Image.LANCZOS)
    im.alpha_composite(icon, (w // 2 - icon_size // 2, 48 * scale))
    d = ImageDraw.Draw(im)

    _centered(d, 178 * scale, "手机遥控台", _font(FONT_BOLD, 23 * scale), TITLE, w)

    # 一条短分隔线，比整段文字更轻
    line_w, line_h = 56 * scale, 3 * scale
    d.rounded_rectangle(
        [w // 2 - line_w // 2, 214 * scale, w // 2 + line_w // 2, 214 * scale + line_h],
        radius=line_h // 2,
        fill=ACCENT,
    )

    _centered(d, 226 * scale, "手机自动化遥控台", _font(FONT_REG, 11 * scale), SUBTITLE, w)
    _centered(d, 286 * scale, "Archermind", _font(FONT_REG, 9 * scale), FOOTER, w)

    return im.convert("RGB")


def build_small(scale: int) -> Image.Image:
    size = 55 * scale
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon = Image.open(ASSETS / "app.png").convert("RGBA")
    pad = max(1, 2 * scale)
    inner = size - pad * 2
    icon = icon.resize((inner, inner), Image.LANCZOS)
    im.alpha_composite(icon, (pad, pad))
    return im


def main() -> None:
    build_big(2).save(OUT / "wizard-big@2x.png", optimize=True)
    build_big(1).resize((164, 314), Image.LANCZOS).save(OUT / "wizard-big.png", optimize=True)
    build_small(2).save(OUT / "wizard-small@2x.png", optimize=True)
    build_small(1).resize((55, 55), Image.LANCZOS).save(OUT / "wizard-small.png", optimize=True)
    for name in ("wizard-big.png", "wizard-big@2x.png", "wizard-small.png", "wizard-small@2x.png"):
        p = OUT / name
        print(f"{name:22s} {Image.open(p).size} {p.stat().st_size} B")


if __name__ == "__main__":
    main()
