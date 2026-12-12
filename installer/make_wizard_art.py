"""从 Codi 图集生成安装向导插画（左栏大图 + 右上角小图）。

角色图集来源及许可见 assets/README.md。
`WizardImageFile` / `WizardSmallImageFile` 支持多分辨率（按 DPI 自动挑）：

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

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
OUT = Path(__file__).resolve().parent

# 图标本身就是浅粉底 + 深梅色图案，这里沿用同一套色
BG_TOP = (255, 250, 253)
BG_BOTTOM = (248, 218, 240)
TITLE = (101, 49, 95)
SUBTITLE = (142, 83, 132)
FOOTER = (174, 111, 158)
ACCENT = (239, 128, 183)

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
    d.text(((w - (right - left)) / 2 - left, y - top), text, font=font, fill=fill)


def _mascot_frame() -> Image.Image:
    return Image.open(ASSETS / "miyu-loader.png").convert("RGBA").crop((0, 0, 192, 208))


def build_big(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    im = _gradient((w, h)).convert("RGBA")
    d = ImageDraw.Draw(im)

    # 柔光、贴纸底座与几颗小星星，和开屏里的 Codi 保持同一套视觉语言。
    glow = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((11 * scale, 38 * scale, 153 * scale, 184 * scale), fill=(255, 255, 255, 170))
    glow = glow.filter(ImageFilter.GaussianBlur(7 * scale))
    im = Image.alpha_composite(im, glow)
    d = ImageDraw.Draw(im)
    d.ellipse((20 * scale, 47 * scale, 144 * scale, 177 * scale),
              fill=(255, 255, 255, 145), outline=(255, 255, 255, 220), width=2 * scale)
    d.rounded_rectangle((34 * scale, 11 * scale, 130 * scale, 31 * scale),
                        radius=10 * scale, fill=(255, 255, 255, 190))
    _centered(d, 15 * scale, "HELLO, THERE!", _font(FONT_BOLD, 9 * scale), SUBTITLE, w)
    for x, y, r in ((20, 74, 5), (139, 75, 4), (20, 153, 3), (143, 157, 5), (122, 40, 3)):
        x, y, r = x * scale, y * scale, r * scale
        d.polygon(((x, y-r), (x+r//3, y-r//3), (x+r, y),
                   (x+r//3, y+r//3), (x, y+r), (x-r//3, y+r//3),
                   (x-r, y), (x-r//3, y-r//3)), fill=(242, 151, 204, 205))

    character = _mascot_frame().resize((132 * scale, 143 * scale), Image.Resampling.LANCZOS)
    im.alpha_composite(character, (16 * scale, 41 * scale))
    d = ImageDraw.Draw(im)

    _centered(d, 205 * scale, "手机遥控台", _font(FONT_BOLD, 21 * scale), TITLE, w)
    line_w, line_h = 54 * scale, 3 * scale
    d.rounded_rectangle(
        [w // 2 - line_w // 2, 240 * scale, w // 2 + line_w // 2, 240 * scale + line_h],
        radius=line_h // 2,
        fill=ACCENT,
    )
    _centered(d, 258 * scale, "让手机场景，轻松发生", _font(FONT_REG, 10 * scale), SUBTITLE, w)
    _centered(d, 289 * scale, "和你一起，慢慢开始", _font(FONT_REG, 9 * scale), FOOTER, w)

    return im.convert("RGB")


def build_small(scale: int) -> Image.Image:
    size = 55 * scale
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse((2 * scale, 2 * scale, 53 * scale, 53 * scale),
                 fill=(255, 237, 248, 255), outline=(237, 181, 216, 255), width=2 * scale)
    # Codi 比 Miyu 窄（首帧 alpha bbox x=40..151），裁框按她的实际宽度收紧，否则脸会显得偏小。
    face = _mascot_frame().crop((31, 0, 161, 133)).resize((49 * scale, 50 * scale), Image.Resampling.LANCZOS)
    character = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    character.alpha_composite(face, (3 * scale, 4 * scale))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((3 * scale, 3 * scale, 52 * scale, 52 * scale), fill=255)
    character.putalpha(Image.composite(character.getchannel("A"), Image.new("L", (size, size)), mask))
    im = Image.alpha_composite(im, character)
    return im


def main() -> None:
    build_big(2).save(OUT / "wizard-big@2x.png", optimize=True)
    build_big(2).resize((164, 314), Image.Resampling.LANCZOS).save(OUT / "wizard-big.png", optimize=True)
    build_small(2).save(OUT / "wizard-small@2x.png", optimize=True)
    build_small(2).resize((55, 55), Image.Resampling.LANCZOS).save(OUT / "wizard-small.png", optimize=True)
    for name in ("wizard-big.png", "wizard-big@2x.png", "wizard-small.png", "wizard-small@2x.png"):
        p = OUT / name
        print(f"{name:22s} {Image.open(p).size} {p.stat().st_size} B")


if __name__ == "__main__":
    main()
