"""从携程公开时刻表和 12306 查候选，实际出卡前再用测试接口核验。"""
from __future__ import annotations

import datetime as dt
import http.cookiejar
import json
import re
import threading
import time
import urllib.parse
import urllib.request

from app.devices.phone_ctl import UiError
from app.infra.runtime_paths import state_dir

STATION_URL = "https://kyfw.12306.cn/otn/resources/js/framework/station_name.js"
QUERY_INIT = "https://kyfw.12306.cn/otn/leftTicket/init"
QUERY_Z = "https://kyfw.12306.cn/otn/leftTicket/queryZ"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36"
STATION_TTL = 30 * 86400
CTRIP_URL = "https://trains.ctrip.com/trainbooking/"
SHANGHAI_ROUTES = tuple(("上海", city) for city in (
    "杭州", "南京", "苏州", "合肥", "宁波", "济南", "北京", "南昌", "长沙", "武汉", "福州", "西安",
))
CITY_SLUGS = {
    "上海": "shanghai", "杭州": "hangzhou", "南京": "nanjing", "苏州": "suzhou",
    "合肥": "hefei", "宁波": "ningbo", "济南": "jinan", "北京": "beijing",
    "南昌": "nanchang", "长沙": "changsha", "武汉": "wuhan", "福州": "fuzhou", "西安": "xian",
    "天津": "tianjin", "广州": "guangzhou", "深圳": "shenzhen", "重庆": "chongqing",
    "成都": "chengdu", "郑州": "zhengzhou", "沈阳": "shenyang", "长春": "changchun",
    "厦门": "xiamen", "南宁": "nanning", "柳州": "liuzhou", "昆明": "kunming",
    "贵阳": "guiyang", "兰州": "lanzhou", "西宁": "xining", "乌鲁木齐": "wulumuqi",
    "吐鲁番": "tulufan", "青岛": "qingdao", "哈尔滨": "haerbin", "石家庄": "shijiazhuang",
}
# 跨铁路区域取样，优先查覆盖多个区域的枢纽。
NATIONAL_ROUTES = (
    ("北京南", "天津西"), ("广州南", "深圳北"),
    ("重庆北", "成都东"), ("武汉", "长沙南"), ("西安北", "郑州东"),
    ("沈阳北", "长春西"), ("福州", "厦门北"), ("南宁东", "柳州"),
    ("昆明南", "贵阳北"), ("兰州西", "西宁"), ("乌鲁木齐", "吐鲁番北"),
    ("北京", "济南"), ("南京", "合肥"), ("杭州", "宁波"), ("青岛", "济南"),
    ("长春", "哈尔滨"), ("石家庄", "郑州"), ("长沙", "南昌"), ("广州", "长沙"),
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
            if rows and rows[0].get("pinyin"):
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
        rows.append({"name": parts[1], "tele": parts[2], "city": parts[7] or parts[1], "pinyin": parts[3]})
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


def _search_12306(day: dt.date, from_city: str, to_city: str, limit: int = 6) -> list[dict]:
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


def _ctrip_city(value):
    name = value.strip().removesuffix("市")
    for city in sorted(CITY_SLUGS, key=len, reverse=True):
        if name == city or name in {city + direction for direction in "东南西北"}:
            return city, CITY_SLUGS[city]
    if name == "上海虹桥":
        return "上海", CITY_SLUGS["上海"]
    # 同名车站的全拼可用于未列入常用枢纽的手填城市。
    for row in city_stations(name):
        if row["city"] == row["name"] and row.get("pinyin"):
            return row["city"], row["pinyin"]
    for row in city_stations(name):
        if row["name"] == name and row.get("pinyin"):
            return row["city"], row["pinyin"]
    return "", ""


def _parse_ctrip(raw, origin, destination):
    match = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw, re.S)
    if not match:
        return []
    state = json.loads(match[1])["props"]["pageProps"]["initialState"]
    records = state["trainSearchInfo"]["trainInfoList"] or []
    rows = []
    for record in records:
        number = record.get("trainNumber") or ""
        start, end = record.get("departureStationName"), record.get("arrivalStationName")
        dep, arr = record.get("departureTime") or "", record.get("arrivalTime") or ""
        if not (start and end and re.fullmatch(r"[A-Z]?\d{1,4}", number) and re.fullmatch(r"\d{2}:\d{2}", dep)):
            continue
        if (origin and start != origin) or (destination and end != destination):
            continue
        rows.append(dict(no=number, from_station=start, to_station=end, dep_t=dep, arr_t=arr))
    return rows


def _search_ctrip(day, origin, destination):
    from_city, from_slug = _ctrip_city(origin)
    to_city, to_slug = _ctrip_city(destination)
    if not (from_slug and to_slug and from_slug != to_slug):
        return []
    url = f"{CTRIP_URL}{from_slug}-{to_slug}?{urllib.parse.urlencode({'date': day.isoformat()})}"
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            raw = response.read().decode(response.headers.get_content_charset() or "utf-8")
        return _parse_ctrip(raw, origin if origin.removesuffix("市") != from_city else "",
                           destination if destination.removesuffix("市") != to_city else "")
    except (OSError, ValueError, KeyError, TypeError):
        return []


def search(day: dt.date, from_city: str, to_city: str, limit: int = 6) -> list[dict]:
    """携程提供候选时刻，最终日期与发车时间由测试接口确认。"""
    rows = _search_ctrip(day, from_city, to_city)
    if not rows:
        rows = _search_12306(day, from_city, to_city, limit)
    rows.sort(key=lambda row: (not "08:00" <= row["dep_t"] < "22:00", row["dep_t"]))
    return rows[:limit]


def candidate_batches(day, r, *, number="", origin="", destination=""):
    """未指定路线时先查上海，再扩到其他铁路区域。"""
    if origin and destination:
        groups = (("", ((origin, destination),)),)
    elif origin:
        groups = ((f"{origin}出发", tuple((origin, end) for end in CITY_SLUGS if end != origin)),)
    elif destination:
        groups = (
            ("上海出发", (("上海", destination),) if destination != "上海" else ()),
            ("全国其他铁路枢纽", tuple((start, destination) for start in CITY_SLUGS
                                     if start not in ("上海", destination))),
        )
    else:
        groups = (("上海出发", SHANGHAI_ROUTES), ("全国其他铁路枢纽", NATIONAL_ROUTES))
    for scope, routes in groups:
        if scope:
            r.step(f"查询 {day} {scope}的候选车次")
        for start, end in routes:
            r.check()
            try:
                rows = search(day, start, end, limit=40 if origin and destination else 24)
            except UiError as exc:
                if origin and destination:
                    raise
                r.log(f"{start} → {end} 查询失败，继续查其他线路：{exc}")
                continue
            if not (origin or destination):
                rows = [row for row in rows if re.fullmatch(r"[GDC]\d{1,4}", row["no"])]
            rows.sort(key=lambda row: (row["no"].upper() != number,
                                       not "08:00" <= row.get("dep_t", "") < "22:00"))
            if rows:
                yield rows


def describe(rows: list[dict], limit: int = 6) -> str:
    return "、".join(f"{r['no']} {r['from_station']}{r['dep_t']}→{r['to_station']}{r['arr_t']}"
                     for r in rows[:limit])
