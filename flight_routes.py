"""按「出发城市 → 到达城市」挑真实航班号（离线索引）。

为什么要有这个模块：测试接口 `/api/flight/detail` 只接受完整航班号，没有
「按城市/时间搜班次」的入参——不带 flightNo 直接 400，前缀/通配一律
NOT_FOUND。所以「用户填重庆→成都就去找真实航班」只能落在一张离线索引上。

`flight_routes.json` 是 2026-12-02 用 10 个航司前缀 × 1-9999 号段逐号扫
`/api/flight/detail` 收来的真实班次表（3862 个城市对、11376 个航班）。
索引只用来「挑候选航班号」；真正的计划起降时间仍然以 prepare() 当次查询
`/api/flight/detail` 的返回为准（接口按日期实时编排，索引里的时刻仅供参考）。
"""
from __future__ import annotations

import json
import threading

from runtime_paths import resource_path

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


def cities() -> list[str]:
    """索引里出现过的城市名（排序后）。"""
    names = set()
    for key in _pairs():
        parts = key.split("|")
        if len(parts) == 2:
            names.update(parts)
    return sorted(names)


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
