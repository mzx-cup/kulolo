"""卡片素材库：把每个场景跑出来的卡片截图存下来，按场景归档。

为什么单独一个模块
------------------
「自动识别卡片」和「把卡片存起来给前端看」是两件事：前者和设备交互有关
（`card_probe`），后者只是文件 + 一份索引。拆开之后，前端要读卡片不用
碰任何设备逻辑，场景侧也不用关心文件怎么命名。

存哪儿
------
`runtime_paths.state_dir() / "cards"`，也就是 `%APPDATA%\\phone-remote\\cards`。
和 fixtures.json 同一个理由：不能放 exe 旁边的临时目录，否则一升级全丢。

索引
----
`cards.json`：`{"<serial>::<scenario_id>": {file, text, keyword, where, ts, title, scenario, serial}}`。
只保留**每个场景最新一张**——这个库的用途是「看这张卡长什么样」，
不是流水账；老图顺手删掉，免得越攒越多。

多设备
------
同一个场景在两台机器上跑，卡片长得不一样（型号/主题/国家不同），所以索引键
带上串号、文件名也带上串号：`<scenario_id>@<serial>.png`。
不传 serial 的老调用仍然按「这个场景最新一张」工作，老数据（键里没有 ::）
也照样能读——读的时候按 `entry["scenario"]` 或键本身兜底。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import app.infra.runtime_paths as runtime_paths

INDEX_NAME = "cards.json"

# 两台设备同时 record() 时，索引是「读-改-写」，必须串行，否则后写的会吞掉先写的
_index_lock = threading.Lock()

_BAD_NAME_RE = re.compile(r"[^0-9A-Za-z._-]+")


def cards_dir() -> Path:
    p = runtime_paths.state_dir() / "cards"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def _index_path() -> Path:
    return runtime_paths.state_dir() / INDEX_NAME


def safe_serial(serial: str | None) -> str:
    """串号进文件名前先洗一遍：只留字母数字和 ._-，其余换成下划线。"""
    s = _BAD_NAME_RE.sub("_", (serial or "").strip())
    return s.strip("._") or ""


def _key(scenario_id: str, serial: str | None) -> str:
    s = safe_serial(serial)
    return f"{s}::{scenario_id}" if s else scenario_id


def load_index() -> dict:
    """读索引。文件坏了就当空的——这只是缓存，不是真相来源。"""
    p = _index_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_index(index: dict) -> None:
    p = _index_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        # 先写临时文件再替换：中途断电也不会留下半个 JSON
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def _entry_serial(sid_key: str, entry: dict) -> str:
    """这条索引属于哪台设备：优先 entry["serial"]，其次键里的 `serial::` 前缀。"""
    s = str(entry.get("serial") or "").strip()
    if s:
        return s
    if "::" in str(sid_key):
        return str(sid_key).split("::", 1)[0]
    return ""


def _entry_scenario(sid_key: str, entry: dict) -> str:
    s = str(entry.get("scenario") or "").strip()
    if s:
        return s
    key = str(sid_key)
    return key.split("::", 1)[1] if "::" in key else key


def record(scenario_id: str, *, title: str, png: bytes,
           text: str = "", keyword: str = "", where: str = "",
           serial: str | None = None, lang: str = "") -> dict:
    """把一张卡片截图登记到某个场景名下，返回写进索引的那条记录。

    同一场景同一台设备重复跑会覆盖；不同设备各存各的，互不影响。
    不带 serial 时退化成老行为（按场景存一份）。

    `lang` 记这张图是在哪种系统语言下拍的（zh / en / ar，见 locale_kit.locale_family）。
    单图卡（同一张卡不随语言变）留空即可；会随语言换文案的卡由前端决定怎么用
    —— 前端只把它当成「真机实拍」追加到沉浸页，不拿它顶掉中/英/阿素材。
    """
    # 挡住「整屏截图被当成卡片素材」这一类脏数据：卡片素材永远是近似正方形
    # （512x512 / 434x434）。2026-11 出过一次事故 —— 抠图分支被跳过，
    # 1208x2644 的锁屏整屏图原样入库，又被拷进 web-src/public/cards/，
    # 前端 512 的坑里塞进全屏图，缩到 36px 什么也看不清。
    # 这里只做尺寸体检，不改像素；挡下来的返回 {}，调用方按「没图」处理。
    try:
        from io import BytesIO as _Bio
        from PIL import Image as _Image
        with _Image.open(_Bio(png)) as _im:
            _w, _h = _im.size
        if max(_w, _h) > 1600 or max(_w, _h) > min(_w, _h) * 2:
            return {}
    except Exception:  # noqa: BLE001 —— 读不出来就交给上游判断
        pass

    s = safe_serial(serial)
    file_name = f"{scenario_id}@{s}.png" if s else f"{scenario_id}.png"
    key = _key(scenario_id, s)
    entry = {
        "scenario": scenario_id,
        "serial": s,
        "title": title,
        "text": text,
        "keyword": keyword,
        "where": where,
        "ts": round(time.time(), 3),
        "file": file_name,
    }
    if lang:
        entry["lang"] = lang
    try:
        d = cards_dir()
        (d / file_name).write_bytes(png)
    except OSError:
        return {}

    with _index_lock:
        index = load_index()
        old = index.get(key)
        index[key] = entry
        _save_index(index)
        # 旧文件如果名字不一样（早期版本留下的），删掉
        if old and old.get("file") and old["file"] != entry["file"]:
            try:
                (cards_dir() / old["file"]).unlink()
            except OSError:
                pass
    return entry


def list_all(serial: str | None = None) -> dict:
    """给前端的索引，按场景 id 返回，顺手标注图还在不在。

    serial 传了就只返回这台设备的；不传则每个场景挑最新的一张（老前端兼容）。
    """
    index = load_index()
    d = cards_dir()
    want = safe_serial(serial)
    out: dict[str, dict] = {}
    for key, entry in index.items():
        if not isinstance(entry, dict):
            continue
        sid = _entry_scenario(key, entry)
        own = _entry_serial(key, entry)
        if want and own and own != want:
            continue
        if want and not own:
            continue        # 指定设备时，没标串号的老记录不混进来
        f = entry.get("file") or (f"{sid}@{own}.png" if own else f"{sid}.png")
        if not (d / f).is_file():
            continue        # 文件被手工删了就别再报给前端
        item = dict(entry)
        item.setdefault("scenario", sid)
        item.setdefault("serial", own)
        prev = out.get(sid)
        if prev is None or float(item.get("ts") or 0) >= float(prev.get("ts") or 0):
            out[sid] = item
    return out


def list_by_serial() -> dict:
    """`{serial: {scenario_id: entry}}`：多设备浮层要按设备分列时用。"""
    index = load_index()
    d = cards_dir()
    out: dict[str, dict] = {}
    for key, entry in index.items():
        if not isinstance(entry, dict):
            continue
        sid = _entry_scenario(key, entry)
        own = _entry_serial(key, entry)
        f = entry.get("file") or (f"{sid}@{own}.png" if own else f"{sid}.png")
        if not (d / f).is_file():
            continue
        item = dict(entry)
        item.setdefault("scenario", sid)
        item.setdefault("serial", own)
        out.setdefault(own, {})[sid] = item
    return out


def find_png(scenario_id: str, serial: str | None = None) -> Path:
    """按场景 id 找到那张卡片 PNG 的路径（**不保证文件还在**）。

    serial 传了就优先取那台设备拍的；那台还没图（或者没指定设备）就挑这个
    场景 ts 最新的一张。一条都没记录时返回「按约定该在的位置」，调用方
    读不到就当没有 —— 和以前 read_png 的行为一致。

    单独拆出来是给缩略图用的：缩略图要把「源文件路径」当缓存指纹的一部分，
    光有字节没法判断源图是不是换过了。
    """
    index = load_index()
    s = safe_serial(serial)
    entry = None
    if s:
        entry = index.get(_key(scenario_id, s))
        if not isinstance(entry, dict):
            entry = None
    if entry is None:
        # 没指定设备 / 指定了但那台还没图：挑这个场景最新的一张
        best = None
        for key, e in index.items():
            if not isinstance(e, dict):
                continue
            if _entry_scenario(key, e) != scenario_id:
                continue
            if best is None or float(e.get("ts") or 0) > float(best.get("ts") or 0):
                best = e
        entry = best
    f = (entry or {}).get("file") or f"{scenario_id}.png"
    return cards_dir() / f


def read_png(scenario_id: str, serial: str | None = None) -> bytes | None:
    """按场景 id 取卡片 PNG；serial 传了就取那台设备那张。没有返回 None。"""
    try:
        return find_png(scenario_id, serial).read_bytes()
    except OSError:
        return None
