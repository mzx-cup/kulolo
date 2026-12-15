"""从 KPLC 官网 #powerschedule 读停电公告日期，给 17.0 停电预警卡定触发日。

为什么要有这个模块：
    `scenario_power_outage.py` 原来把触发日期写死（DEFAULT_YEAR/MONTH/DAY），
    规则 64379 只在「次日有 Nairobi 停电公告」时出卡，所以写死的日期过几天就
    必然失效（KPLC 只提前约 5 天发公告）。这里改成每次现读官网：
    官网 → 最新一期 Power Maintenance Notice PDF → 解析出 NAIROBI REGION 的
    停电日期 → 触发日 = 停电日 − 1 天（规则匹配的是「次日」公告）。

只用标准库（urllib + zlib + re）：PDF 是 Word 导出的，文本全是
BT/Tm/TJ 字面量串，字体带 ToUnicode CMap，自己解一遍就够，
不引入 pymupdf（打包 exe 会平白多十几 MB）。
"""
from __future__ import annotations

import datetime as dt
import re
import ssl
import time
import urllib.request
import zlib
from dataclasses import dataclass

PAGE_URL = "https://www.kplc.co.ke/customer-support"
SECTION_ID = "powerschedule"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TIMEOUT = 60
ATTEMPTS = 3

# 目标常住区：规则 64379 拿 KE-30 / Nairobi 去匹配公告，所以只关心内罗毕大区
REGION_KEYWORD = "NAIROBI"

_PUB = re.compile(r"[A-Z][a-z]{2} \d{2}, \d{4} \d{2}:\d{2} [ap]m")
_TITLE = re.compile(r"Power Maintenance Notice\s*-\s*(\d{2})\.(\d{2})\.(\d{4})")
_PDF = re.compile(r'href="(https://www\.kplc\.co\.ke/storage/[^"]+\.pdf)"')


class KplcSiteError(RuntimeError):
    """官网读不到 / 解析不出来时抛，调用方必须显式处理（不静默退回写死日期）。"""


@dataclass(frozen=True)
class Notice:
    published: str          # 官网页面上显示的发布时间，原样保留
    notice_date: dt.date    # 标题里的公告日期（Power Maintenance Notice - DD.MM.YYYY）
    url: str                # PDF 地址


@dataclass(frozen=True)
class Entry:
    region: str             # NAIROBI REGION / CENTRAL RIFT REGION ...
    county: str             # PARTS OF MACHAKOS COUNTY（可能为空）
    area: str               # AREA: 后面那串
    date: dt.date           # 停电日期
    time_range: str         # 原始时间串，解析不出就留空
    start: tuple[int, int] | None   # (时, 分)，解析不出为 None


@dataclass(frozen=True)
class Suggestion:
    outage_date: dt.date    # 公告里的停电日
    trigger_date: dt.date   # 手机要拨到的日期 = 停电日 − 1 天
    area: str
    time_range: str
    notice_url: str
    published: str


# ───────────────────────── HTTP ─────────────────────────

def _get(url: str, *, timeout: int = TIMEOUT, attempts: int = ATTEMPTS) -> bytes:
    """GET 一个网址，返回字节。官网偶发超时/断连，重试几次再放弃。"""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                         "Accept": "*/*"})
            ctx = ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - 官网什么错都可能出，统一重试
            last = exc
            if attempt < attempts:
                time.sleep(2.0)
    raise KplcSiteError(f"读不到 {url}（试了 {attempts} 次）：{last}")


def fetch_page(url: str = PAGE_URL) -> bytes:
    return _get(url)


def fetch_pdf(url: str) -> bytes:
    return _get(url)


# ───────────────────────── 网页解析 ─────────────────────────

def _section(html: str) -> str:
    """截出 #powerschedule 那一段（Livewire 组件，止于下一个 wire:id）。"""
    start = html.find(f'id="{SECTION_ID}"')
    if start < 0:
        return html
    nxt = html.find("wire:id=", start + 40)
    return html[start:nxt if nxt > start else start + 60000]


def list_notices(page: bytes | str) -> list[Notice]:
    """把 #powerschedule 里的公告卡片解析成 Notice 列表（网页顺序 = 新→旧）。"""
    html = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    sec = _section(html)
    pubs = list(_PUB.finditer(sec))
    out: list[Notice] = []
    seen: set[str] = set()
    for i, pm in enumerate(pubs):
        chunk = sec[pm.start():pubs[i + 1].start() if i + 1 < len(pubs) else len(sec)]
        tm = _TITLE.search(chunk)
        um = _PDF.search(chunk)
        if not tm or not um:
            continue
        url = um.group(1)
        if url in seen:
            continue
        seen.add(url)
        try:
            ndate = dt.date(int(tm.group(3)), int(tm.group(2)), int(tm.group(1)))
        except ValueError:
            continue
        out.append(Notice(published=pm.group(0).strip(), notice_date=ndate, url=url))
    if not out:
        raise KplcSiteError("官网页面里没解析出任何 Power Maintenance Notice")
    return out


# ───────────────────────── PDF 文本提取（纯标准库） ─────────────────────────

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)endobj", re.S)
_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_BT = re.compile(rb"BT(.*?)ET", re.S)
_TM = re.compile(rb"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+Tm")
_TF = re.compile(rb"/(\w+)\s+([-\d.]+)\s+Tf")
_TOK = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>")
_NUM = re.compile(rb"-?\d+(?:\.\d+)?")


def _objects(data: bytes) -> dict[int, bytes]:
    return {int(m.group(1)): m.group(3) for m in _OBJ.finditer(data)}


def _stream_of(obj: bytes) -> bytes | None:
    m = _STREAM.search(obj)
    if not m:
        return None
    raw = m.group(1)
    head = obj[:m.start()]
    if b"/FlateDecode" in head:
        for fn in (zlib.decompress, lambda b: zlib.decompressobj().decompress(b)):
            try:
                return fn(raw)
            except zlib.error:
                continue
        return None
    return raw


def _utf16(hex_digits: bytes) -> str:
    try:
        return bytes.fromhex(hex_digits.decode("ascii")).decode("utf-16-be", "replace")
    except ValueError:
        return ""


def _cmap(data: bytes) -> dict[int, str]:
    out: dict[int, str] = {}
    for blk in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            out[int(src, 16)] = _utf16(dst)
    for blk in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, arr in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", blk, re.S):
            base = int(lo, 16)
            for i, dst in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", arr)):
                out[base + i] = _utf16(dst)
        for lo, hi, dst in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            lo_i, hi_i, start = int(lo, 16), int(hi, 16), int(dst, 16)
            for code in range(lo_i, hi_i + 1):
                out[code] = chr(start + (code - lo_i))
    return out


def _page_fonts(objs: dict[int, bytes], page: bytes) -> dict[str, dict[int, str]]:
    res = page
    m = re.search(rb"/Resources\s+(\d+)\s+0\s+R", page)
    if m:
        res = objs.get(int(m.group(1)), b"")
    fdict = b""
    fm = re.search(rb"/Font\s+(\d+)\s+0\s+R", res)
    if fm:
        fdict = objs.get(int(fm.group(1)), b"")
    else:
        fm2 = re.search(rb"/Font\s*<<(.*?)>>", res, re.S)
        if fm2:
            fdict = fm2.group(1)
    out: dict[str, dict[int, str]] = {}
    for name, num in re.findall(rb"/(\w+)\s+(\d+)\s+0\s+R", fdict):
        fobj = objs.get(int(num), b"")
        tu = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fobj)
        if not tu:
            continue
        cm = _stream_of(objs.get(int(tu.group(1)), b""))
        if cm:
            out[name.decode("latin-1")] = _cmap(cm)
    return out


def _page_order(objs: dict[int, bytes]) -> list[int]:
    """按 Pages 树走一遍，拿到页对象号顺序（不靠对象号大小猜）。"""
    root = None
    for num, body in objs.items():
        if re.search(rb"/Type\s*/Catalog", body):
            m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", body)
            if m:
                root = int(m.group(1))
                break
    order: list[int] = []
    seen: set[int] = set()

    def walk(num: int) -> None:
        if num in seen:
            return
        seen.add(num)
        body = objs.get(num, b"")
        kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
        if kids:
            for k in re.findall(rb"(\d+)\s+0\s+R", kids.group(1)):
                walk(int(k))
        elif re.search(rb"/Type\s*/Page[^s]", body):
            order.append(num)

    if root is not None:
        walk(root)
    if not order:
        order = [n for n, b in sorted(objs.items()) if re.search(rb"/Type\s*/Page[^s]", b)]
    return order


_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f",
        b"(": b"(", b")": b")", b"\\": b"\\"}


def _unescape(lit: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(lit):
        c = lit[i:i + 1]
        if c != b"\\":
            out += c
            i += 1
            continue
        nxt = lit[i + 1:i + 2]
        if nxt in _ESC:
            out += _ESC[nxt]
            i += 2
        elif nxt.isdigit():
            oct_digits = lit[i + 1:i + 4]
            m = re.match(rb"[0-7]{1,3}", oct_digits)
            out.append(int(m.group(0), 8) & 0xFF)
            i += 1 + len(m.group(0))
        else:
            out += nxt
            i += 2
    return bytes(out)


def _decode(tok: bytes, cmap: dict[int, str], two_byte: bool) -> str:
    if tok.startswith(b"<"):
        raw = bytes.fromhex(re.sub(rb"\s", b"", tok[1:-1]).decode("ascii") or "")
    else:
        raw = _unescape(tok[1:-1])
    out = []
    if two_byte:
        for j in range(0, len(raw) - 1, 2):
            code = (raw[j] << 8) | raw[j + 1]
            out.append(cmap.get(code, ""))
    else:
        for b in raw:
            ch = cmap.get(b)
            out.append(ch if ch is not None else bytes([b]).decode("cp1252", "replace"))
    return "".join(out)


def _page_width(objs: dict[int, bytes], page: bytes) -> float:
    """页宽（pt）。KPLC 公告是横向 A4，双栏排版要靠它定栏界。"""
    for body in (page, *objs.values()):
        m = re.search(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]", body)
        if m:
            return float(m.group(3)) - float(m.group(1))
    return 612.0


def pdf_lines(data: bytes) -> list[str]:
    """把 PDF 提成按阅读顺序排好的文本行（纯标准库）。

    KPLC 的公告是**双栏**排版（左栏 NAIROBI REGION 起，右栏 WESTERN REGION 起），
    整页按 y 排序会把左右两栏的同一行拼在一起，区域/县/AREA 就全串了。
    所以每页先按 x 切成左右两栏，栏内再按 y 从上到下排，栏与栏之间顺序拼接。
    """
    objs = _objects(data)
    lines: list[str] = []
    for pnum in _page_order(objs):
        page = objs.get(pnum, b"")
        fonts = _page_fonts(objs, page)
        cnums = []
        cm = re.search(rb"/Contents\s+(\d+)\s+0\s+R", page)
        if cm:
            cnums = [int(cm.group(1))]
        else:
            ca = re.search(rb"/Contents\s*\[(.*?)\]", page, re.S)
            if ca:
                cnums = [int(x) for x in re.findall(rb"(\d+)\s+0\s+R", ca.group(1))]
        content = b"\n".join(filter(None, (_stream_of(objs.get(n, b"")) for n in cnums)))
        if not content:
            continue
        runs: list[tuple[float, float, str]] = []
        for bt in _BT.finditer(content):
            blk = bt.group(1)
            tm = _TM.search(blk)
            tf = _TF.search(blk)
            if not tm:
                continue
            x, y = float(tm.group(5)), float(tm.group(6))
            size = float(tf.group(2)) if tf else 10.0
            cmap = fonts.get(tf.group(1).decode("latin-1"), {}) if tf else {}
            two_byte = bool(cmap) and max(cmap) > 255
            parts: list[str] = []
            for tok in _TOK.finditer(blk):
                parts.append(_decode(tok.group(0), cmap, two_byte))
            text = "".join(parts)
            if text.strip():
                runs.append((y, x, text, size))
        width = _page_width(objs, page)
        mid = width / 2.0
        left = [r for r in runs if r[1] < mid]
        right = [r for r in runs if r[1] >= mid]
        # 只有两栏都真的有内容才分栏；单栏页（个别期是通栏）整页排
        columns = [left, right] if (len(left) >= 5 and len(right) >= 5) else [runs]
        for col in columns:
            col.sort(key=lambda r: (-round(r[0], 1), r[1]))
            cur_y = None
            cur: list[tuple[float, str, float]] = []
            for y, x, text, size in col:
                if cur_y is None or abs(y - cur_y) > 2.0:
                    if cur:
                        lines.append(_join_runs(cur))
                    cur_y = y
                    cur = []
                cur.append((x, text, size))
            if cur:
                lines.append(_join_runs(cur))
    return [_clean_dashes(ln) for ln in lines]


def _clean_dashes(text: str) -> str:
    """把各种破折号归一成单个 ASCII '-'。

    Word 导出的 PDF 里 en-dash 会解成 \\x00（字体 ToUnicode 没映射），紧挨着的
    还有一个真连字符，直接 replace 出来是「-–」这种双破折号。只影响展示用的
    time_range，日期本身不受影响。
    """
    text = re.sub(r"[\u2012\u2013\u2014\u2212\x00]+", "-", text)
    return re.sub(r"-{2,}", "-", text)


def _join_runs(runs: list[tuple[float, str, float]]) -> str:
    """同一行里的文本块按 x 排序拼起来；间距明显大于字号就补一个空格。"""
    out = ""
    prev_end = None
    for x, text, size in sorted(runs, key=lambda r: r[0]):
        if prev_end is not None and x - prev_end > size * 0.22 and not out.endswith(" "):
            out += " "
        out += text
        prev_end = x + len(text) * size * 0.5
    return re.sub(r"[ \t]{2,}", " ", out).strip()


# ───────────────────────── 公告正文解析 ─────────────────────────

_REGION = re.compile(r"^([A-Z][A-Z .&'\-]*\bREGION)\s*$")
_COUNTY = re.compile(r"^((?:PARTS? OF\s+)?[A-Z][A-Z .&'\-]*\bCOUNTY)\s*$")
_AREA = re.compile(r"^AREA\s*:\s*(.+)$", re.I)
_DATE = re.compile(r"DATE\s*:\s*(?:[A-Za-z]+\s+)?(\d{1,2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{4})", re.I)
_TIME = re.compile(r"TIME\s*:\s*(.+)$", re.I)
_START = re.compile(r"(\d{1,2})\s*[.:]\s*(\d{2})\s*([AP])\.?\s*M\.?", re.I)


def parse_entries(lines: list[str]) -> list[Entry]:
    """从公告正文行里抽出「区域 / 县 / AREA / DATE / TIME」条目。"""
    entries: list[Entry] = []
    region = ""
    county = ""
    area = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        rm = _REGION.match(line)
        if rm:
            region = rm.group(1).strip()
            county = ""
            i += 1
            continue
        cm = _COUNTY.match(line)
        if cm:
            county = cm.group(1).strip()
            i += 1
            continue
        am = _AREA.match(line)
        if am:
            # 同一行万一粘了下一条的 DATE:/AREA:，在标记处截断
            area = re.split(r"\s+(?:DATE|AREA|TIME)\s*:", am.group(1).strip())[0].strip()
            # 这行同时粘着 DATE: 时不能 continue —— 否则这条的日期就被吞掉了
            if not _DATE.search(line):
                i += 1
                continue
        dm = _DATE.search(line)
        if dm:
            try:
                date = dt.date(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
            except ValueError:
                i += 1
                continue
            time_range = ""
            tm = _TIME.search(line[dm.end():])
            if tm:
                time_range = tm.group(1).strip()
            else:
                for j in range(i + 1, min(i + 3, len(lines))):
                    tm2 = _TIME.search(lines[j])
                    if tm2:
                        time_range = tm2.group(1).strip()
                        break
                    if _AREA.match(lines[j]) or _DATE.search(lines[j]) or _REGION.match(lines[j]):
                        break
            start = None
            sm = _START.search(time_range)
            if sm:
                hh = int(sm.group(1)) % 12
                if sm.group(3).upper() == "P":
                    hh += 12
                start = (hh, int(sm.group(2)))
            entries.append(Entry(region=region, county=county, area=area,
                                 date=date, time_range=time_range, start=start))
            i += 1
            continue
        i += 1
    return entries


def entries_from_pdf(data: bytes) -> list[Entry]:
    return parse_entries(pdf_lines(data))


def fetch_entries(*, url: str = PAGE_URL, notices: int = 1) -> tuple[list[Entry], Notice]:
    """读官网 → 取最新 notices 期公告 → 返回（条目列表, 该期 Notice）。"""
    page = fetch_page(url)
    found = list_notices(page)
    notice = found[0]
    entries = entries_from_pdf(fetch_pdf(notice.url))
    if not entries:
        raise KplcSiteError(f"公告 {notice.url} 里没解析出任何停电条目")
    for extra in found[1:notices]:
        try:
            entries += entries_from_pdf(fetch_pdf(extra.url))
        except KplcSiteError:
            continue
    return entries, notice


def suggest(entries: list[Entry], notice: Notice,
            *, today: dt.date | None = None,
            accept=None) -> Suggestion:
    """挑一个可用的内罗毕停电日，返回触发日建议。

    today 缺省用本机当天。accept(day) 可传一个「这天设备侧能不能出卡」的判定
    （scenario 里传 kplc_api 的匹配结果），返回 False 的日子会被跳过。

    只接受**停电日晚于 today** 的日子：触发日 = 停电日 − 1 天，停电日等于
    today 时触发日就落到昨天，手机时间拨到过去后规则会当成「昨天/今天」，
    常住区的 5 夜证据也会因为离设备当前日期太远被 cleanupExpiredGeoCache 清掉。
    实在没有未来的日子（公告已经过期）时退回「最近的一个过去日」，至少
    能让报错信息里带上一个具体日期。
    """
    today = today or dt.date.today()
    cands = [e for e in entries if REGION_KEYWORD in e.region.upper()]
    if not cands:
        raise KplcSiteError("最新公告里没有 NAIROBI REGION 的停电条目")
    by_date: dict[dt.date, Entry] = {}
    for e in sorted(cands, key=lambda e: e.date):
        by_date.setdefault(e.date, e)
    upcoming = [d for d in sorted(by_date) if d > today]
    pool = upcoming or sorted(by_date, reverse=True)
    for day in pool:
        if accept is not None and not accept(day):
            continue
        e = by_date[day]
        return Suggestion(outage_date=day, trigger_date=day - dt.timedelta(days=1),
                          area=e.area, time_range=e.time_range,
                          notice_url=notice.url, published=notice.published)
    raise KplcSiteError("内罗毕的停电日都过不了设备侧校验（kplc_api 匹配不上）")