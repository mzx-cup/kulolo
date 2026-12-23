r"""KPLC 停电公告：查询 + 按 atomicbrain 的匹配规则预判。

为什么要这个模块
----------------
停电三张卡（64379 预警 / 64380 省电 / 64381 恢复）都靠 atomicbrain 自己拉
KPLC 公告再匹配，匹配失败时**一行日志都不打**，设备上只能看到「等了 90 秒没出卡」。
而且三张卡的匹配强度不一样：

* 64379 用 `blackout/d;->d()` → 只要 region/area 里含关键词（WEAK）就算命中；
* 64380 用 `blackout/d;->c()`、64381 用 `f()` → **必须 STRONG**，而 STRONG 只在
  「关键词是 KE-\d+ 且等于公告的 county / noticeId」时才成立。

真实 KPLC 数据的 county 全是 "PARTS OF XXX COUNTY" 或空，永远不会等于 KE-30，
所以省电/恢复两张卡在真实公告下**结构上就不可能出卡**。在跑 5 分钟设备流程之前
先用这个模块判一次，把「数据不满足」和「设备没触发」区分开。
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
import urllib.request

BASE_URL = "https://test-os-atomic.transsion-os.com"
COUNTY_CODE = re.compile(r"KE-\d+", re.IGNORECASE)
PURE_DIGITS = re.compile(r"\d+")


def fetch(start_date: dt.date, page_size: int = 500) -> list[dict]:
    """按 startDate 拉公告（接口只认这个参数，别的过滤参数一律 400）。"""
    query = urllib.parse.urlencode({"pageNum": 1, "pageSize": int(page_size),
                                    "startDate": start_date.isoformat()})
    url = BASE_URL + "/api/kplc/outages?" + query
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"KPLC 公告接口请求失败：{exc}") from exc
    data = result.get("data") or {}
    return [item for item in (data.get("list") or []) if isinstance(item, dict)]


def _text(item: dict, key: str) -> str:
    return str(item.get(key) or "")


def _contains(haystack: str, needle: str) -> bool:
    """对应 APK 里的 v(a,b)：小写包含，且两端是边界（字母数字）才算。"""
    haystack, needle = haystack.lower(), needle.lower()
    if not needle or needle not in haystack:
        return False
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        left_ok = start == 0 or not haystack[start - 1].isalnum()
        right_ok = end == len(haystack) or not haystack[end].isalnum()
        if left_ok and right_ok:
            return True
        start = haystack.find(needle, start + 1)
    return False


def strength(item: dict, keywords) -> str:
    """返回 STRONG / WEAK / NONE，语义与 `blackout/d;->a()` 对齐。"""
    strong = weak = False
    region, area = _text(item, "region"), _text(item, "area")
    county, notice = _text(item, "county"), _text(item, "noticeId")
    for keyword in keywords:
        keyword = str(keyword or "").strip()
        if not keyword or PURE_DIGITS.fullmatch(keyword):
            continue
        if COUNTY_CODE.fullmatch(keyword):
            # KE-xx 只和 county / noticeId 比，不比 region
            if keyword.upper() == county.upper() or keyword.upper() == notice.upper():
                strong = True
            elif _contains(county, keyword) or _contains(notice, keyword):
                strong = True
            continue
        if _contains(region, keyword) or _contains(area, keyword) or _contains(county, keyword):
            weak = True
    if strong:
        return "STRONG"
    if weak:
        return "WEAK"
    return "NONE"


def on_day(items, day: dt.date) -> list[dict]:
    prefix = day.isoformat()
    return [item for item in items if _text(item, "outageDate").startswith(prefix)]


def matches(items, day: dt.date, keywords, need_strong: bool = False) -> list[dict]:
    ranks = ("STRONG",) if need_strong else ("STRONG", "WEAK")
    return [item for item in on_day(items, day) if strength(item, keywords) in ranks]


def describe(items, day: dt.date, keywords, limit: int = 3) -> str:
    rows = []
    for item in on_day(items, day):
        rank = strength(item, keywords)
        if rank == "NONE":
            continue
        rows.append(f"{_text(item, 'region')}/{_text(item, 'area') or _text(item, 'county')}"
                    f" [{rank}] {_text(item, 'startTime')[11:16]}-{_text(item, 'endTime')[11:16]}")
    if not rows:
        return f"{day} 没有和 {'/'.join(keywords)} 相关的公告"
    return f"{day}：" + "；".join(rows[:limit])
