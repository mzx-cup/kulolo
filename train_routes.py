"""按「出发城市 → 到达城市」从 12306 查真实车次（测试接口只认车次号）。

为什么要这个模块：测试服务 `/api/train/status` 只接受 `{trainStation, depdate,
trainNumber}`，不带 trainNumber 直接 FAILED，没有「按站对搜班次」的入参。
12306 的公开余票接口正好能补这一块：给定出发/到达站电报码 + 日期，它返回当天
所有经停车次。我们只拿「车次号 + 上下车站 + 时刻」三样，真正出卡仍然由
`/api/train/status` 用这个车次号查计划时刻与检票口（那份数据才是手机侧认的）。

站名 → 电报码用 12306 的 `station_name.js`（3423 站），带磁盘缓存，30 天刷新。
"""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import re
import threading
import time
import urllib.parse
import urllib.request

from phone_ctl import UiError
from runtime_paths import state_dir

STATION_URL = "https://kyfw.12306.cn/otn/resources/js/framework/station_name.js"
QUERY_INIT = "https://kyfw.12306.cn/otn/leftTicket/init"
QUERY_Z = "https://kyfw.12306.cn/otn/leftTicket/queryZ"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36"
STATION_TTL = 30 * 86400
# 跨铁路区域取样，车次与上车站每天从 12306 读取。
NATIONAL_ROUTES = (
    ("北京南", "天津西"), ("上海虹桥", "杭州东"), ("广州南", "深圳北"),
    ("重庆北", "成都东"), ("武汉", "长沙南"), ("西安北", "郑州东"),
    ("沈阳北", "长春西"), ("福州", "厦门北"), ("南宁东", "柳州"),
    ("昆明南", "贵阳北"), ("兰州西", "西宁"), ("乌鲁木齐", "吐鲁番北"),
)
_lock = threading.Lock()
_cookie = None


def _station_path():
    return state_dir() / "12306-stations.json"


def _load_stations():
    path = _station_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(data.get("fetched") or 0) < STATION_TTL:
            rows = data.get("stations") or []
            if rows:
                return rows
    except (OSError, ValueError, TypeError):
        pass
    return None


def _fetch_stations():
    request = urllib.request.Request(STATION_URL, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8", "replace")
    except OSError as exc:
        raise UiError(f"拉取 12306 站名表失败（需要联网）：{exc}") from exc
    rows = []
    for chunk in raw.split("@"):
        parts = chunk.split("|")
        # @bjb|北京北|VAP|beijingbei|bjb|0|0357|北京|||
        if len(parts) < 8 or not parts[2]:
            continue
        rows.append({"name": parts[1], "tele": parts[2], "city": parts[7] or parts[1]})
    if not rows:
        raise UiError("12306 站名表解析失败：没有解析出任何车站")
    try:
        _station_path().parent.mkdir(parents=True, exist_ok=True)
        _station_path().write_text(json.dumps({"fetched": time.time(), "stations": rows},
                                             ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return rows


def stations():
    with _lock:
        return _load_stations() or _fetch_stations()


def city_stations(city: str) -> list[dict]:
    """把城市名收敛成该城市的车站列表（含同名站）。"""
    raw = str(city or "").strip()
    if not raw:
        return []
    trimmed = raw[:-1] if raw.endswith("市") else raw
    rows = stations()
    exact = [r for r in rows if r["city"] == trimmed or r["name"] == trimmed]
    if exact:
        return exact
    # 「重庆北」这种站名：站名精确命中第一次已经处理；再按前缀补一层
    prefix = [r for r in rows if r["name"].startswith(trimmed) or r["city"].startswith(trimmed)]
    return prefix


def _opener():
    global _cookie
    if _cookie is not None:
        return _cookie
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", UA)]
    try:
        opener.open(QUERY_INIT, timeout=25).read()
    except OSError as exc:
        raise UiError(f"12306 余票查询初始化失败（需要联网）：{exc}") from exc
    _cookie = (opener, jar)
    return _cookie


def _query(day: dt.date, from_tele: str, to_tele: str) -> list[str]:
    global _cookie
    query = urllib.parse.urlencode({
        "leftTicketDTO.train_date": day.isoformat(),
        "leftTicketDTO.from_station": from_tele,
        "leftTicketDTO.to_station": to_tele,
        "purpose_codes": "ADULT",
    })
    request = urllib.request.Request(QUERY_Z + "?" + query, headers={"User-Agent": UA})
    last_error = None
    # 12306 偶发返回空/非 JSON（同一进程连着查多个站对时尤其明显），
    # 重建会话再试一次即可；两次都失败才算真的查不到。
    for attempt in range(2):
        opener, _jar = _opener()
        try:
            with opener.open(request, timeout=30) as response:
                raw = response.read()
            payload = json.loads(raw.decode("utf-8", "replace") or "{}")
        except (OSError, ValueError) as exc:
            last_error = exc
            _cookie = None
            time.sleep(1.0 + attempt)
            continue
        data = payload.get("data") or {}
        return data.get("result") or []
    raise UiError(f"12306 车次查询失败（已重试一次）：{last_error}")


def search(day: dt.date, from_city: str, to_city: str, limit: int = 6) -> list[dict]:
    """返回该城市对当天可查到的车次（按发车时刻排序）。

    每项：{"no", "from_station", "to_station", "dep_t", "arr_t"}。
    """
    origins = city_stations(from_city)
    targets = city_stations(to_city)
    if not origins:
        raise UiError(f"12306 站名表里没有「{from_city}」这个车站，请填城市名或站名（例如 重庆 / 重庆北）")
    if not targets:
        raise UiError(f"12306 站名表里没有「{to_city}」这个车站，请填城市名或站名（例如 成都 / 成都东）")
    names = {r["tele"]: r["name"] for r in stations()}
    found = {}
    for origin in origins[:3]:
        for target in targets[:3]:
            for line in _query(day, origin["tele"], target["tele"]):
                # 12306 的一行是 59 个 | 分隔字段，经典下标：
                # 0=secretStr 1=按钮文案 2=train_no 3=车次 4=始发站电报码
                # 5=终到站电报码 6=本次上车站 7=本次下车站 8=发车 9=到达
                cell = line.split("|")
                if len(cell) < 10:
                    continue
                number = cell[3].strip()
                dep_t, arr_t = cell[8].strip(), cell[9].strip()
                if not re.fullmatch(r"[A-Z]?\d{1,4}[A-Z]?", number or ""):
                    continue
                if not dep_t or ":" not in dep_t:
                    continue
                key = (number, cell[6], cell[7])
                if key in found:
                    continue
                found[key] = {
                    "no": number,
                    "from_station": names.get(cell[6], origin["name"]),
                    "to_station": names.get(cell[7], target["name"]),
                    "dep_t": dep_t,
                    "arr_t": arr_t if ":" in (arr_t or "") else "",
                }
    rows = sorted(found.values(), key=lambda x: x["dep_t"])
    return rows[:max(1, int(limit))]


def describe(rows: list[dict], limit: int = 6) -> str:
    return "、".join(f"{r['no']} {r['from_station']}{r['dep_t']}→{r['to_station']}{r['arr_t']}"
                     for r in rows[:limit])
