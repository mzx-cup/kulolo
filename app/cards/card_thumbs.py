"""卡片缩略图：把卡片原图现场缩成小图，结果落盘缓存。

场景中心每行左边是 30px 的缩略图，原来直接吃 512×512、200~400KB 的 PNG
素材；实拍图更夸张，是 1080×2364 的整屏截图，单张能到 2MB。三十条一起滚，
等于边滚边下十几 MB，还要在展开的同一帧里把几十张大图解码出来 —— 于是就有
「划快了先白一片，等一秒才出来」的延迟感，以及展开时的掉帧。

现在统一走这里派生一档小图（WebP，宽度 96 / 192 两档，通常 3~5KB，比原图
小 50~100 倍）。缓存按「源文件路径 + mtime + 大小 + 目标宽度」算指纹：源图
重跑覆盖后指纹自动变，浏览器不会再拿到旧图，也不用谁去清缓存。

派生失败（源图损坏 / Pillow 抽风）一律返回 None，调用方退回原图，界面上
最多是「慢一点」，不会变成裂图。
"""
from __future__ import annotations

import hashlib
import io
import threading
from pathlib import Path

from PIL import Image

import app.infra.runtime_paths as runtime_paths

# WebP 质量：缩略图只有几十个像素宽，q80 和 q95 肉眼分不出来，体积差一倍
QUALITY = 80
# 请求宽度夹在这个区间里：太小会糊成一团，超过 512 也没意义（原图本身就 512）
MIN_W = 32
MAX_W = 512
DEFAULT_WIDTH = 96

_lock = threading.Lock()


def thumbs_dir() -> Path:
    """缩略图缓存目录（跟卡片实拍图放同一个状态目录下）。"""
    d = runtime_paths.state_dir() / "thumbs"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def clamp_width(w) -> int:
    try:
        n = int(w)
    except (TypeError, ValueError):
        return DEFAULT_WIDTH
    if n <= 0:
        return DEFAULT_WIDTH
    return max(MIN_W, min(MAX_W, n))


def cache_name(src: Path, width: int) -> str:
    """缓存文件名 = 内容指纹 + 宽度。指纹里带 mtime，源图一改就换名字。"""
    try:
        st = src.stat()
        raw = f"{src}|{st.st_mtime_ns}|{st.st_size}|{width}".encode("utf-8", "replace")
    except OSError:
        raw = f"{src}|{width}".encode("utf-8", "replace")
    digest = hashlib.sha1(raw).hexdigest()[:20]
    return f"{digest}-{width}.webp"


def warm(sources, widths=(DEFAULT_WIDTH,)) -> int:
    """预热：把一批源图提前缩好（服务启动后后台跑一次）。

    场景中心首屏是几十张缩略图同时发请求，冷启动那一下要现场缩 —— 单张
    10ms 上下，三十张也就几百毫秒，但叠在首屏渲染上仍然看得见。这里提前
    在后台线程里烧一遍，等用户真滚到那儿时磁盘缓存已经就位（命中约 1ms）。

    返回成功生成的张数；任何异常都吞掉，预热失败不影响功能。
    """
    done = 0
    for src in sources:
        for width in widths:
            try:
                if thumb(Path(src), width) is not None:
                    done += 1
            except Exception:  # noqa: BLE001 — 预热永远不该把主流程带崩
                pass
    return done


def thumb(src: Path, width) -> tuple[bytes, str] | None:
    """取缩略图字节；第二项是 ETag（= 缓存文件名）。

    命中磁盘缓存直接读，没命中才现场缩。任何异常都返回 None。
    """
    width = clamp_width(width)
    try:
        if not src.is_file():
            return None
        name = cache_name(src, width)
        cached = thumbs_dir() / name
        try:
            return cached.read_bytes(), name
        except OSError:
            pass  # 没缓存，往下现场生成
        data = _render(src, width)
        if not data:
            return None
        with _lock:
            try:
                tmp = cached.with_suffix(".webp.tmp")
                tmp.write_bytes(data)
                tmp.replace(cached)
            except OSError:
                pass  # 写不进去就每次现算，功能不受影响
        return data, name
    except OSError:
        return None


def _render(src: Path, width: int) -> bytes | None:
    """按宽度等比缩成 WebP。

    不做方形裁切：缩略图容器有的用 object-fit: cover（场景中心 30px），
    有的用 contain（最近使用 / 舞台卡），裁了反而跟现在看到的构图不一样。
    这里只等比缩小，怎么摆放交给 CSS 决定，视觉表现和改之前完全一致。
    """
    try:
        with Image.open(src) as im:
            im.load()
            if im.width > width:
                h = max(1, round(im.height * width / im.width))
                im = im.resize((width, h), Image.Resampling.LANCZOS)
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA")
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=QUALITY, method=4)
            return buf.getvalue()
    except (OSError, ValueError):
        return None
