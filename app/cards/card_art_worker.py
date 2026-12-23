"""将实拍卡片裁切隔离到短生命周期进程。

Windows 加载原生库时可能卡住其他线程的启动，包括 HTTP 接收循环。
父进程只通过匿名管道传递截图，不落盘。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

TIMEOUT = 15


def stable_capture(capture, box):
    """只比较卡片区域，不受状态栏时钟、设备电量等变化影响。"""
    from io import BytesIO
    from time import sleep
    from PIL import Image, ImageChops

    previous = None
    for attempt in range(4):
        if attempt:
            sleep(.25)
        png = capture()
        if not png:
            continue
        with Image.open(BytesIO(png)) as frame:
            sample = frame.crop(box).convert("RGB").resize((64, 64), Image.Resampling.BOX)
        if previous is not None:
            # 允许局部秒数和小图标刷新，不接受大面积位移。
            histogram = ImageChops.difference(previous, sample).convert("L").histogram()
            if sum(histogram[15:]) <= 64 * 64 * .035:
                return png
        previous = sample
    raise ValueError("轮播画面尚未稳定，保留已有实拍")


def _verified_box(nodes, hit):
    import app.cards.card_probe as card_probe

    widget = card_probe.find_widget(nodes)
    if not widget:
        raise ValueError("桌面已离开智慧建议")
    texts = card_probe.card_area_texts(nodes, widget)
    keys = (hit.keyword,) if hit.keyword else (hit.text,)
    if not card_probe._match_home(nodes, widget, texts, keys):
        raise ValueError("轮播已切换，保留原卡片实拍")
    box = card_probe.card_box(nodes, widget)
    if not box:
        raise ValueError("未找到卡片本体")
    return box


def capture_card(dev, hit):
    """截图前后核对目标，避免在等待画面稳定期间轮播切到另一张卡。"""
    box = _verified_box(dev.dump(), hit)
    png = stable_capture(dev.screenshot_png, box)
    if _verified_box(dev.dump(), hit) != box:
        raise ValueError("截图期间卡片位置发生变化，保留已有实拍")
    return png, box


def _card_edges(image, box):
    """在粗框四边寻找跨越大半边长的颜色突变，忽略局部文字、图标和相邻卡片。"""
    from statistics import median

    x, y, right, bottom = box
    w, h = right - x, bottom - y
    if min(w, h) < 12 or not (0 <= x < right <= image.width and 0 <= y < bottom <= image.height):
        raise ValueError("卡片框超出截图范围")
    if abs(w - h) > min(w, h) * .15:
        return box  # 非方形专用卡保持控件原始比例
    pixels = image.load()
    edges = []
    detected = 0
    for vertical, edge, direction in ((True, x, 1), (True, right, -1),
                                      (False, y, 1), (False, bottom, -1)):
        length = w if vertical else h
        limit = image.width if vertical else image.height
        samples = [(y if vertical else x) + round((h if vertical else w) * i / 30)
                   for i in range(7, 24)]
        best, found = 0, edge
        # 横向紧邻时钟组件，向外搜索过远会误认相邻组件的右边缘。
        outward = .025 if vertical else .05
        for offset in range(-round(outward * length), round(.14 * length) + 1):
            pos = edge + direction * offset
            if not 0 < pos < limit:
                continue
            gaps = []
            for q in samples:
                a, b = ((pixels[pos - 1, q], pixels[pos, q]) if vertical
                        else (pixels[q, pos - 1], pixels[q, pos]))
                gaps.append(max(abs(i - j) for i, j in zip(a, b)))
            # 优先选靠近测量框的连续边线，避免把内部分隔线当成外框。
            score = min(80, median(gaps)) / (1 + 18 * abs(offset) / length)
            if score > best and sum(v >= 10 for v in gaps) >= 13:
                best, found = score, pos
        if best >= 8:
            detected += 1
        edges.append(found if best >= 8 else edge)
    if detected < 3:
        raise ValueError("无法可靠识别至少三条卡片边界，保留已有实拍")
    l, r, t, b = edges
    if abs((r - l) - (b - t)) > max(5, .035 * min(w, h)):
        raise ValueError("卡片边界不完整，保留已有实拍")
    return l, t, r, b


def render(png, box, size=512):
    """正常采集和子进程异常回退共用同一套边界、内缩和抗锯齿透明遮罩。"""
    from io import BytesIO
    from PIL import Image, ImageDraw

    image = Image.open(BytesIO(png)).convert("RGB")
    l, t, r, b = _card_edges(image, box)
    side = min(r - l, b - t)
    inset = max(2, round(side * .011))
    card = image.crop((l + inset, t + inset, r - inset, b - inset))
    dims = (r - l, b - t)
    if size:
        ratio = size / max(dims)
        dims = tuple(round(v * ratio) for v in dims)
    # 最终尺寸下按像素覆盖率计算透明度，避免锐化滤波在圆角外留下半透明散点。
    scale = 8
    mask = Image.new("L", (dims[0] * scale, dims[1] * scale))
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, mask.width - 1, mask.height - 1), radius=round(min(mask.size) * .165), fill=255)
    card = card.resize(dims, Image.Resampling.LANCZOS)
    card.putalpha(mask.resize(dims, Image.Resampling.BOX))
    card = card.convert("RGBa").convert("RGBA")
    if size:
        canvas = Image.new("RGBA", (size, size))
        canvas.paste(card, ((size - card.width) // 2, (size - card.height) // 2))
        card = canvas
    output = BytesIO()
    card.save(output, "PNG")
    return output.getvalue()


def crop(png: bytes, box, sid: str) -> bytes:
    cmd = [sys.executable]
    cwd = None
    if not getattr(sys, "frozen", False):
        # 源码模式：以 python -m app.cards.card_art_worker 启动，工作目录固定为仓库根，
        # 这样无论主进程从哪个 cwd 启动都能导入 app 包。打包后由主 exe 自己处理该开关。
        cmd.extend(["-m", "app.cards.card_art_worker"])
        cwd = str(Path(__file__).resolve().parents[2])
    cmd.extend(["--card-art-worker", *map(str, box)])
    try:
        result = subprocess.run(
            cmd, input=png, capture_output=True, timeout=TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, "OPENBLAS_NUM_THREADS": "1"},
            cwd=cwd,
        )
        if result.returncode == 2:
            raise ValueError(result.stderr.decode("utf8", errors="replace"))
        if result.returncode or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError(f"exit={result.returncode}, {result.stderr[-500:]!r}")
        return result.stdout
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
        import app.infra.app_log as app_log
        app_log.warn("卡片裁切进程异常，改用 Pillow 按框裁切", scenario=sid, error=str(exc))
        return render(png, box, size=None)


def run() -> None:
    box = tuple(map(int, sys.argv[2:]))
    try:
        sys.stdout.buffer.write(render(sys.stdin.buffer.read(), box=box))
    except ValueError as exc:
        sys.stderr.buffer.write(str(exc).encode("utf8"))
        raise SystemExit(2) from exc


if __name__ == "__main__":
    run()
