"""航班号候选索引。计划日期、时刻和状态由测试接口实时核验。"""
from __future__ import annotations

import json
import re
import threading
import urllib.request
from collections import defaultdict
from itertools import zip_longest
from functools import lru_cache

from app.infra.runtime_paths import resource_path

FILE_NAME = "flight_routes.json"
_lock = threading.Lock()
_cache: dict | None = None


def _load() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            path = resource_path(FILE_NAME)
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            _cache = data if isinstance(data, dict) else {}
        return _cache


def _pairs() -> dict:
    pairs = _load().get("pairs")
    return pairs if isinstance(pairs, dict) else {}


@lru_cache(maxsize=1)
def cities() -> list[str]:
    """索引里出现过的城市名（排序后）。"""
    names = set()
    for key in _pairs():
        parts = key.split("|")
        if len(parts) == 2:
            names.update(parts)
    return sorted(names)


@lru_cache(maxsize=1024)
def normalize_city(text: str) -> str:
    """把用户输入（重庆 / 重庆市 / 重庆北 / 上海虹桥机场）收敛成索引里的城市名。

    先精确匹配；匹配不上再找「以某个城市名开头」的最长前缀，这样站名/机场名
    也能用（重庆北 → 重庆、上海虹桥 → 上海）。找不到原样返回，交给调用方报错。
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    known = cities()
    if raw in known:
        return raw
    trimmed = raw[:-1] if raw.endswith("市") else raw
    if trimmed in known:
        return trimmed
    for name in sorted(known, key=len, reverse=True):
        if raw.startswith(name) or trimmed.startswith(name):
            return name
    return trimmed


def candidates(dep_city: str, arr_city: str) -> list[dict]:
    """返回该城市对的候选航班，按计划起飞时刻排序；没有这条城市对就返回空。

    每项：{"no": 航班号, "dep_t": "HH:MM", "arr_t": "HH:MM"}。
    """
    dep = normalize_city(dep_city)
    arr = normalize_city(arr_city)
    if not dep or not arr:
        return []
    rows = _pairs().get(dep + "|" + arr) or []
    result = []
    for row in rows:
        try:
            number, dep_t, arr_t = row[0], row[1], row[2]
        except (IndexError, TypeError):
            continue
        result.append({"no": str(number).upper(), "dep_t": str(dep_t), "arr_t": str(arr_t)})
    return result


def has_pair(dep_city: str, arr_city: str) -> bool:
    return bool(candidates(dep_city, arr_city))


# 自动扩展时优先覆盖国内各区域；目的地从候选索引中取，不预设终点。
DOMESTIC_HUBS = (
    "广州", "重庆", "成都", "北京", "深圳", "杭州", "南京", "武汉", "西安", "昆明",
    "长沙", "厦门", "福州", "青岛", "济南", "大连", "沈阳", "哈尔滨", "长春", "郑州",
    "贵阳", "南宁", "海口", "三亚", "兰州", "乌鲁木齐", "银川", "西宁", "呼和浩特",
    "太原", "天津", "石家庄", "合肥", "南昌", "宁波", "温州", "珠海", "拉萨",
)


SCHEDULE_SLUGS = dict(zip(DOMESTIC_HUBS, (
    "guangzhou", "chongqing", "chengdu", "beijing", "shenzhen", "hangzhou", "nanjing", "wuhan",
    "xi-an", "kunming", "changsha", "xiamen", "fuzhou", "qingdao", "jinan", "dalian", "shenyang",
    "harbin", "changchun", "zhengzhou", "guiyang", "nanning", "haikou", "sanya", "lanzhou",
    "urumqi", "yinchuan", "xining", "hohhot", "taiyuan", "tianjin", "shijiazhuang", "hefei",
    "nanchang", "ningbo", "wenzhou", "zhuhai", "lhasa",
), strict=True), 上海="shanghai")

_SCHEDULE_NUMBER = re.compile(r'<p[^>]*class="flight-no[^"]*"[^>]*>\s*([A-Z0-9]{2,3}\d{2,4})\s*</p>')
_SCHEDULE_TIME = {
    key: re.compile(r"""test-item=['"]flightSchedule_""" + field + r"""['"]>\s*(\d{2}:\d{2})""")
    for key, field in (("dep_t", "deptime"), ("arr_t", "arrtime"))
}


def _parse_schedule(raw):
    matches = list(_SCHEDULE_NUMBER.finditer(raw))
    rows = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        segment = raw[match.end():end]
        if 'class="txt-direct">Nonstop<' not in segment:
            continue
        times = {key: pattern.search(segment) for key, pattern in _SCHEDULE_TIME.items()}
        if all(times.values()):
            rows.append(dict(no=match[1], **{key: stamp[1] for key, stamp in times.items()}))
    return rows


def live_candidates(origin, destination):
    start, end = SCHEDULE_SLUGS.get(origin), SCHEDULE_SLUGS.get(destination)
    if not (start and end and start != end):
        return []
    url = f"https://www.trip.com/hot/{start}-to-{end}-flight-time/"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return _parse_schedule(response.read().decode("utf-8", "replace"))
    except OSError:
        return []


def route_groups(origin: str, destination: str):
    if origin and destination:
        yield "", [(origin, destination)]
        return
    by_origin = defaultdict(list)
    for key in _pairs():
        start, end = key.split("|", 1)
        if (not origin or start == origin) and (not destination or end == destination):
            by_origin[start].append((start, end))
    if origin:
        yield origin + "出发", by_origin[origin]
        return
    yield "上海出发", by_origin["上海"]
    for tier in zip_longest(*(by_origin[city] for city in DOMESTIC_HUBS)):
        # 交错各城市的去向，先覆盖更多区域，再查次热门线路。
        routes = [route for route in tier if route]
        if routes:
            yield "全国其他城市出发", routes
