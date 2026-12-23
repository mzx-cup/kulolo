"""按包名在网络共享盘上找安装包，再交给 adb 装。

卡片场景要「用户选了哪个 App 就把哪个装上」，但共享盘上的文件名是人手工起的
（yango_full.apk / Ximalaya_android.apk / Didi_8.0.20_arm64.apk），
按文件名猜包名一定会挂。这里直接读安装包自己的 AndroidManifest.xml
（Android 二进制 AXML，用标准库 struct 解析，**不依赖 androguard**），
拿到真实 package 再比对。

两个坑（改这个文件前先看）：

1. AXML 前 8 字节是 type(2) headerSize(2) size(4)，第一个 chunk（字符串池）
   的起点是 unpack_from("<H", data, 2)[0]，不是偏移 4 处那个 4 字节长度
   （那是整个文件大小）。取错会报 unpack_from requires a buffer of at
   least N bytes。
2. 根元素名是小写的 manifest，不是 AndroidManifest。写错会让每个 APK
   都返回 None，而且没有任何报错。

XAPK（zip 里是 manifest.json + 一堆分包）没有 AndroidManifest.xml，
包名从 manifest.json 的 package_name 读。
"""
from __future__ import annotations

import json
import io
import os
import struct
import time
import zipfile
from pathlib import Path

from app.cards.card_inject import SHARE_APK_DIR

# 共享盘上的包目录（与 card_inject / scenario_app_suggest 同一个前缀）
SHARE_DIR = Path(SHARE_APK_DIR)
# 本地兜底目录：共享盘上暂时没传包时，手工放一个到这里也能装
LOCAL_DIR = Path(__file__).resolve().parents[2] / "apks"

# 扫描预算：整个盘递归太慢，限定层数与总时长
MAX_DEPTH = 3
SCAN_BUDGET_SEC = 25.0

_APK_SUFFIXES = (".apk", ".xapk")

# package_of 的缓存键是 (路径, 字节数, mtime)，文件被重新上传就会自动失效，
# 不拿固定字节数当门槛（共享盘上的包会被反复重传）。
_PKG_CACHE: dict[tuple[str, int, int], str | None] = {}


def _string_pool(data: bytes, off: int) -> tuple[list[str] | None, int]:
    """解析 AXML 字符串池 chunk，返回 (字符串表, 下一个 chunk 的偏移)。"""
    if off + 8 > len(data) or struct.unpack_from("<H", data, off)[0] != 0x0001:
        return None, off
    hsize = struct.unpack_from("<H", data, off + 2)[0]
    csize = struct.unpack_from("<I", data, off + 4)[0]
    count = struct.unpack_from("<I", data, off + 8)[0]
    flags = struct.unpack_from("<I", data, off + 16)[0]
    start = struct.unpack_from("<I", data, off + 20)[0]
    utf8 = bool(flags & 0x100)
    base = off + start
    out: list[str] = []
    for i in range(count):
        idx = struct.unpack_from("<I", data, off + hsize + 4 * i)[0]
        p = base + idx
        if utf8:
            # 1 或 2 字节的字符数前缀，随后才是 UTF-8 正文
            n = data[p]
            p += 1
            if n & 0x80:
                p += 1
            n = data[p]
            p += 1
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p]
                p += 1
            out.append(data[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            out.append(data[p:p + n * 2].decode("utf-16-le", "replace"))
    return out, off + csize


def axml_package(data: bytes) -> str | None:
    """从二进制 AndroidManifest.xml 里读根元素 <manifest package="...">。"""
    if len(data) < 8 or struct.unpack_from("<H", data, 0)[0] != 0x0003:
        return None
    pool, off = _string_pool(data, struct.unpack_from("<H", data, 2)[0])
    if pool is None:
        return None
    while off + 8 <= len(data):
        ctype, hsize, csize = struct.unpack_from("<HHI", data, off)
        if csize < 8 or off + csize > len(data):
            break
        if ctype == 0x0102:                     # START_ELEMENT
            name_idx = struct.unpack_from("<I", data, off + 20)[0]
            if name_idx < len(pool) and pool[name_idx] == "manifest":
                # chunk 头 16 字节 + 4 字节命名空间，才是属性段的 <HHH>
                a_start, a_size, a_count = struct.unpack_from("<HHH", data, off + 24)
                abase = off + 16 + a_start
                for i in range(a_count):
                    a = abase + i * a_size
                    if a + 20 > len(data):
                        break
                    nidx = struct.unpack_from("<I", data, a + 4)[0]
                    raw = struct.unpack_from("<I", data, a + 8)[0]
                    if nidx < len(pool) and pool[nidx] == "package":
                        if raw != 0xFFFFFFFF and raw < len(pool):
                            return pool[raw]
                        return None
                return None
        off += csize
    return None


def package_of(path: str | Path) -> str | None:
    """读安装包自己的包名。APK 读 AndroidManifest.xml，XAPK 读 manifest.json。

    读不出来（截断、不是 zip、清单缺失）一律返回 None，由调用方跳过。
    """
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    key = (str(p).lower(), st.st_size, int(st.st_mtime))
    if key in _PKG_CACHE:
        return _PKG_CACHE[key]

    pkg: str | None = None
    try:
        with zipfile.ZipFile(p) as zf:
            names = set(zf.namelist())
            if "AndroidManifest.xml" in names:
                pkg = axml_package(zf.read("AndroidManifest.xml"))
            elif "manifest.json" in names:      # XAPK
                meta = json.loads(zf.read("manifest.json").decode("utf-8", "replace"))
                val = meta.get("package_name") or meta.get("package")
                pkg = str(val) if val else None
    except Exception:                            # noqa: BLE001  坏包当「不认识」处理
        pkg = None
    _PKG_CACHE[key] = pkg
    return pkg


def is_xapk(path: str | Path) -> bool:
    """XAPK 不能走 adb install，必须拆包后 install-multiple。"""
    try:
        with zipfile.ZipFile(path) as zf:
            return "manifest.json" in set(zf.namelist())
    except Exception:                            # noqa: BLE001
        return False


def xapk_modules(path: str | Path) -> list[str]:
    """XAPK 里待安装的 .apk 条目名（按 base → ABI → dpi → 其他的顺序）。

    顺序不能靠 zip 里的物理顺序：adb install-multiple 走 streamed install 时
    所有分包进同一个 session，base 包必须排第一，顺序错了系统直接报
    INSTALL_FAILED_INVALID_APK。
    """

    def _rank(item: dict) -> int:
        sid = str(item.get("id") or "").lower()
        if sid == "base":
            return 0
        if "arm" in sid or "x86" in sid or "mips" in sid:
            return 1
        if "dpi" in sid:              # hdpi / xhdpi / xxhdpi ...
            return 2
        return 3

    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "manifest.json" not in names:
                return []
            meta = json.loads(zf.read("manifest.json").decode("utf-8", "replace"))
            entries = [e for e in (meta.get("split_apks") or [])
                       if isinstance(e, dict) and e.get("file") in names
                       and str(e["file"]).endswith(".apk")]
            # 排序键必须是 (rank, 原序)：rank 在前才能保证 base 排第一。
            # 写成 (原序, rank) 时 rank 只在原序打平时起作用，等于没排 ——
            # XAPK 里 split_apks 恰好把 base 写在第一位才显得正常，换个
            # 打包工具就会 base 落到中间，install-multiple 直接失败。
            order = {e["file"]: (_rank(e), i) for i, e in enumerate(entries)}
            mods = [e["file"] for e in entries]
            # 清单里没列、但 zip 里有的 .apk 也一起装，排在最后
            mods += [n for n in names if n.endswith(".apk") and n not in order]
            mods.sort(key=lambda n: order.get(n, (9, len(entries))))
            return mods
    except Exception:                            # noqa: BLE001
        return []


def abi_of(path: str | Path) -> dict[str, int]:
    """统计 APK / XAPK 全部分包的 native ABI，不能把 XAPK 误判成无 native 库。"""
    out: dict[str, int] = {}
    def count_names(names):
        for name in names:
            parts = name.split("/")
            if len(parts) == 3 and parts[0] == "lib" and parts[2].endswith(".so"):
                out[parts[1]] = out.get(parts[1], 0) + 1
    try:
        with zipfile.ZipFile(path) as zf:
            count_names(zf.namelist())
            if "manifest.json" in zf.namelist():
                for name in zf.namelist():
                    if name.lower().endswith(".apk"):
                        with zipfile.ZipFile(io.BytesIO(zf.read(name))) as split:
                            count_names(split.namelist())
    except Exception:                            # noqa: BLE001
        return {}
    return out


def device_abis(dev) -> tuple[str, ...]:
    raw = dev.shell("getprop ro.product.cpu.abilist").strip()
    if not raw:
        raw = dev.shell("getprop ro.product.cpu.abi").strip()
    return tuple(x.strip() for x in raw.split(",") if x.strip())


def _candidates(dirs, max_depth: int, budget: float):
    """按层数/时间预算遍历目录，产出候选安装包路径。"""
    deadline = time.time() + budget
    for root in dirs:
        root = str(root)
        if not os.path.isdir(root):
            continue
        base_depth = len(Path(root).parts)
        for cur, subdirs, files in os.walk(root):
            if time.time() > deadline:
                return
            if len(Path(cur).parts) - base_depth >= max_depth:
                subdirs[:] = []
            for f in files:
                if f.lower().endswith(_APK_SUFFIXES):
                    yield Path(cur) / f


def scan(dirs=None, *, max_depth: int = MAX_DEPTH,
         budget: float = SCAN_BUDGET_SEC) -> dict[str, Path]:
    """扫一遍给定的目录，返回 {包名: 路径}。同名包以先找到的为准。"""
    found: dict[str, Path] = {}
    for path in _candidates(dirs if dirs is not None else (LOCAL_DIR, SHARE_DIR),
                            max_depth, budget):
        pkg = package_of(path)
        if pkg and pkg not in found:
            found[pkg] = path
    return found


def find(package: str, *, dirs=None, max_depth: int = MAX_DEPTH,
         budget: float = SCAN_BUDGET_SEC) -> Path | None:
    """按包名找安装包：先本地 apks/，再共享盘；找不到返回 None。"""
    return scan(dirs, max_depth=max_depth, budget=budget).get(package)


def available(*, dirs=None, max_depth: int = MAX_DEPTH,
              budget: float = SCAN_BUDGET_SEC) -> list[str]:
    """列出能自动装的包名，供报错时告诉用户「盘上现在有什么」。"""
    return sorted(scan(dirs, max_depth=max_depth, budget=budget))
