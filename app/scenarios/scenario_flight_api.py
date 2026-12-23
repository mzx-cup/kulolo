"""正式环境查询航班，测试环境可模拟业务状态并恢复原数据。"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from http.client import RemoteDisconnected
from itertools import chain, islice

import app.domain.flight_routes as flight_routes
from app.devices.phone_ctl import UiError
from app.infra.runtime_paths import state_dir
from app.domain.trip_environment import PRODUCTION_URL, TEST_URL, uses_test_cloud

_lock = threading.Lock()
_DELAY_QUERY_SECONDS = 180
_OTHER_QUERY_SECONDS = 90
_DELAY_QUERY_WORKERS = 12
_delay_queries = ThreadPoolExecutor(max_workers=_DELAY_QUERY_WORKERS, thread_name_prefix="flight-delay")
_schedule_queries = ThreadPoolExecutor(max_workers=3, thread_name_prefix="flight-schedule")

# 「上次这趟城市对用的是哪班」记在状态目录里：同城对下次一键运行先试它，
# 它被取消再自动换下一班。这样既不会每次从头扫候选池，也不会一直钉在
# 最早那班已经停飞的航班上。
def _last_path():
    return state_dir() / "flight-last.json"


def _read_last() -> dict:
    try:
        data = json.loads(_last_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def last_flight(dep_city: str, arr_city: str) -> str:
    if not dep_city or not arr_city:
        return ""
    return str(_read_last().get(dep_city + "|" + arr_city) or "")


def remember_flight(dep_city: str, arr_city: str, number: str) -> None:
    if not dep_city or not arr_city or not number:
        return
    data = _read_last()
    data[dep_city + "|" + arr_city] = number
    try:
        _last_path().parent.mkdir(parents=True, exist_ok=True)
        _last_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

def is_cancelled(row) -> str:
    """航班是否已取消；是则返回接口给的取消文案，否则返回空串。

    实测这个接口的 `FlightCancelTime` 与 `FlightStateNum` 当天都是 None，
    唯一的取消信号是 `FlightState` 文案（如「提前取消」「取消」）。所以只能
    按文案判，不能指望那两个结构化字段。
    """
    state = str(row.get("FlightState") or "").strip()
    stamp = str(row.get("FlightCancelTime") or "").strip()
    if stamp and stamp.lower() not in ("none", "null", "0"):
        return state or "已取消"
    if any(word in state.lower() for word in ("取消", "cancel")):
        return state or "已取消"
    return ""


class FlightLookupError(UiError):
    """The flight service rejected a query for a particular candidate."""


class _FlightRejections(list):
    """Keep the final summary and publish every exclusion while the search runs."""

    def __init__(self, runner=None):
        super().__init__()
        self.runner = runner

    def append(self, reason):
        super().append(reason)
        if self.runner:
            self.runner.log("航班搜索 · 排除 " + reason)
            match = re.match(r"([A-Z0-9]{2,3}\d{2,4})\b", reason)
            self.runner.emit({"t": "flight_search", "status": "excluded",
                              "number": match[1] if match else "", "detail": reason})


def post(path, body, *, production=False):
    querying = path == "/api/flight/detail"
    if production and not querying:
        raise UiError("正式环境的航班客户端只允许查询业务数据")
    base_url = PRODUCTION_URL if production else TEST_URL
    headers = {"Content-Type": "application/json"}
    token = "" if production else os.environ.get("FLIGHT_TEST_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else "Bearer " + token
    request = urllib.request.Request(base_url + path, method="POST", headers=headers,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"))
    backoff = (0.5, 1.0, 0) if querying else (0,)
    for delay in backoff:
        try:
            with urllib.request.urlopen(request, timeout=12 if querying else 25) as response:
                result = json.load(response)
            break
        except (OSError, ValueError) as exc:
            cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            transient = (isinstance(cause, (RemoteDisconnected, TimeoutError, ssl.SSLEOFError, ConnectionResetError,
                                             ConnectionAbortedError))
                         or isinstance(exc, urllib.error.HTTPError) and exc.code in (502, 503, 504))
            if not (delay and transient):
                suffix = "（已重试 2 次）" if querying and transient else ""
                raise UiError(f"航班接口 {path} 请求失败{suffix}：{exc}") from exc
            time.sleep(delay)
    if not isinstance(result, dict) or result.get("code") != 0:
        error = FlightLookupError if querying else UiError
        raise error(f"航班接口 {path} 返回失败：{str(result)[:400]}")
    return result


def _time(value):
    try:
        return dt.datetime.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise UiError(f"接口计划起降时间无效：{value}") from exc


def _with_public_schedules(candidates, runner):
    """首选未命中时补充携程国际版时刻表，仍由业务接口核实日期和状态。"""
    first = next(candidates, None)
    routes = (("上海", "北京"), ("广州", "北京"), ("成都", "上海"))
    if runner:
        runner.log("查询携程国际版 Trip.com 公开时刻表，计划班次仍需正式云核实")
    jobs = {_schedule_queries.submit(flight_routes.live_candidates, *route): route for route in routes}
    deadline = time.monotonic() + 18
    if first:
        yield first
    done, pending = wait(jobs, timeout=max(0, deadline - time.monotonic()))
    if runner and pending:
        runner.log(f"携程时刻表 · {len(pending)} 条航线超时，继续使用已取得的候选和本地索引")
    for job in pending:
        job.cancel()
    pools = deque()
    for job, route in jobs.items():
        if job not in done:
            continue
        try:
            rows = job.result()
        except (OSError, ValueError):
            rows = []
        if runner:
            runner.log(f"携程时刻表 · {route[0]} → {route[1]}，读取 {len(rows)} 个计划班次")
        pools.append(iter([(row["no"], *route) for row in rows]))
    seen = {first} if first else set()
    while pools:
        pool = pools.popleft()
        item = next(pool, None)
        if item is None:
            continue
        pools.append(pool)
        for candidate in (item, next(candidates, None)):
            if candidate and candidate not in seen:
                seen.add(candidate)
                yield candidate
    yield from (item for item in candidates if item not in seen)


def _candidate_flights(number, origin, destination, phase, lead, runner, *, delay_day=None):
    seen = set()
    if number and (delay_day or not (origin or destination)):
        seen.add((number, origin, destination))
        yield number, origin, destination

    china_now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    near_departure = delay_day == china_now.date()

    def daytime(row):
        text = row.get("arr_t") if phase == "baggage" else row.get("dep_t")
        try:
            hour = int((text or "").split(":")[0])
        except ValueError:
            return 2
        if phase != "baggage":
            hour = (hour - lead) % 24
        return 0 if 8 <= hour < 22 else 1

    def delay_priority(item):
        row, _, _, priority = item
        try:
            departure = dt.time.fromisoformat(row.get("dep_t", ""))
        except ValueError:
            return row["no"] != priority, float("inf")
        minutes = departure.hour * 60 + departure.minute
        return row["no"] != priority, abs(minutes - (china_now.hour * 60 + china_now.minute))

    def route_candidates(start, end):
        if runner:
            runner.check()
        # 在线时刻表只用于明确指定的城市对。留空路线时上海出发就有 142 对，
        # round_robin 会先取每一对的首班；若逐对联网（每次最多 5 秒），
        # 第一班业务查询之前界面就会卡在「查询上海出发的候选航班」。
        # 宽范围搜索先用本地索引，逐班交给业务接口核验当天状态。
        online = (flight_routes.live_candidates(start, end)
                  if phase != "delay" and origin and destination else [])
        rows = online + flight_routes.candidates(start, end)
        priority = number or (last_flight(start, end) if origin and destination else "")
        rows.sort(key=lambda row: (row["no"] != priority, daytime(row)))
        if origin and destination and rows and priority:
            yield {"no": priority}, start, end, priority
        for row in rows:
            yield row, start, end, priority

    def round_robin(pools):
        while pools:
            pool = pools.popleft()
            item = next(pool, None)
            if item is not None:
                pools.append(pool)
                yield item

    groups = flight_routes.route_groups(origin, destination)
    if phase == "checkin" and not origin:
        # 先取上海首班，然后穿插各城市，避免上海耗尽整个查询时限。
        groups = iter(groups)
        _, local = next(groups, ("", []))
        others = chain.from_iterable(routes for _, routes in groups)
        routes = list(round_robin(deque([iter(local), others])))
        groups = [("上海及全国其他城市出发", routes)]
    previous_scope = None
    for scope, routes in groups:
        if runner and scope and scope != previous_scope:
            runner.step(f"查询{scope}的候选航班")
        previous_scope = scope
        pools = deque(route_candidates(start, end) for start, end in routes)
        ranked = sorted(chain.from_iterable(pools), key=delay_priority) if near_departure else round_robin(pools)
        for row, start, end, _ in ranked:
            item = row["no"], start, end
            if item not in seen:
                seen.add(item)
                yield item


def _query_details(candidates, day, runner, *, production, phase):
    """限时并行查询候选航班，逐班报告进度。"""
    query_seconds = _DELAY_QUERY_SECONDS if phase == "delay" else _OTHER_QUERY_SECONDS
    deadline = time.monotonic() + query_seconds
    report_at = time.monotonic() + 5
    requests = {}
    checked = set()
    width = 1  # Give the first choice a chance before querying more flights.
    while batch := list(islice(candidates, width)):
        width = _DELAY_QUERY_WORKERS
        pending = {}
        for candidate in batch:
            number = candidate[0]
            if number not in requests:
                query = {"flightNo": number, "flightDate": day.isoformat()}
                if runner:
                    runner.log(f"航班搜索 · 查询第 {len(requests) + 1} 班：{number} "
                               f"{candidate[1] or '任意出发地'} → {candidate[2] or '任意目的地'}（{day}）")
                    runner.emit({"t": "flight_search", "status": "checking", "number": number,
                                 "route": f"{candidate[1] or '任意出发地'} → {candidate[2] or '任意目的地'}",
                                 "index": len(requests) + 1})
                requests[number] = _delay_queries.submit(post, "/api/flight/detail", query,
                                                          production=production)
            pending.setdefault(requests[number], []).append(candidate)
        while pending:
            if runner:
                runner.check()
            now = time.monotonic()
            if now >= deadline:
                for future, waiting in pending.items():
                    future.cancel()
                    if runner:
                        for candidate in waiting:
                            runner.emit({"t": "flight_search", "status": "excluded",
                                         "number": candidate[0], "detail": "航班接口查询超时"})
                if runner:
                    runner.log(f"航班搜索 · 已达 {query_seconds} 秒查询时限，"
                               f"核对 {len(checked)} 班；以下汇总已查航班的排除原因")
                return
            if runner and now >= report_at:
                runner.log(f"正在核对{'正式' if production else '测试'}环境航班，"
                           f"已查 {len(checked)} 班，当前批次 {len(pending)} 班（日期 {day}）")
                report_at = now + 5
            done, _ = wait(pending, timeout=min(0.25, deadline - now), return_when=FIRST_COMPLETED)
            for future in done:
                for candidate in pending.pop(future):
                    checked.add(candidate[0])
                    yield (*candidate, future)


def _route_matches(row, start, end):
    def matches(city, *names):
        if not city:
            return True
        known = {flight_routes.normalize_city(name) for name in names if name}
        known.intersection_update(flight_routes.cities())
        return not known or city in known

    return (matches(start, row.get("FlightDep"), row.get("FlightDepAirport"))
            and matches(end, row.get("FlightArr"), row.get("FlightArrAirport")))


def prepare(day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60,
            dep_city="", arr_city="", runner=None, production=False):
    if source not in ("query", "manual"):
        raise UiError("航班信息来源只能是自动查询或手动填写")
    number = number.strip().upper()
    if number and not re.fullmatch(r"(?:[A-Z]{2,3}\d{2,4}|\d[A-Z]\d{3,4})", number):
        raise UiError("航班号格式无效，例如 FM9101")
    if production and source == "manual":
        raise UiError("正式环境按实际航班数据触发。请选「自动查询真实航班」，可指定真实航班号。")
    if source == "manual" and not number:
        raise UiError("手动填写必须提供航班号")
    errors = _FlightRejections(runner)
    closed_trips = {row.get("id") for row in (records or ()) if row.get("closed")}
    if production and phase == "transfer" and number and f"{number}_{day.isoformat()}" in closed_trips:
        raise UiError(f"{number} 的抵达行程已被手机关闭，重复写短信无法重建。请更换航班或留空自动选班。")
    dep_key = flight_routes.normalize_city(dep_city)
    arr_key = flight_routes.normalize_city(arr_city)
    production_delay = production and phase == "delay"
    candidates = (iter([(number, "", "")]) if source == "manual"
                  else _candidate_flights(number, dep_key, arr_key, phase, lead_hours, runner,
                                          delay_day=day if phase == "delay" else None))
    if production and phase == "transfer" and not number:
        # 手机已采纳过实际抵达时间的行程即使尚未关闭，也可能不再发布 ARRIVED。
        used = closed_trips | {t.get("id") for t in (records or ())
                               if (t.get("facts") or {}).get("actArr")}
        candidates = (item for item in candidates if f"{item[0]}_{day.isoformat()}" not in used)
    if production and phase == "checkin" and not (number or dep_key or arr_key):
        candidates = _with_public_schedules(candidates, runner)
    details = (_query_details(candidates, day, runner, production=production, phase=phase) if source == "query"
               else ((*candidate, None) for candidate in candidates))
    looked_up = {}
    unavailable = set()
    origins = set()
    lookup = (lambda path, query: post(path, query, production=True)) if production else post
    for candidate, start_city, end_city, future in details:
        if runner:
            runner.check()
        if production and phase == "transfer" and f"{candidate}_{day.isoformat()}" in closed_trips:
            reason = f"{candidate} 的抵达行程已被手机关闭，重复写短信无法重建"
            errors.append(reason)
            continue
        query = {"flightNo": candidate, "flightDate": day.isoformat()}
        try:
            if candidate not in looked_up:
                looked_up[candidate] = future.result() if future else lookup("/api/flight/detail", query)
            original = looked_up[candidate]
        except UiError as exc:
            if source == "manual" or number:
                raise
            errors.append(f"{candidate}：{exc}")
            continue
        source_data = original.get("data") or {}
        if source == "query" and source_data.get("status") == "FAILED":
            message = str(source_data.get("message") or "未返回原因")
            errors.append(f"{candidate} 航班查询失败：{message}")
            if "数据源暂不可用" in message:
                unavailable.add(candidate)
                if start_city:
                    origins.add(start_city)
                # 首班及后续四批均报告上游故障时，避免持续请求。
                if len(unavailable) >= 1 + 4 * _DELAY_QUERY_WORKERS and len(unavailable) == len(looked_up):
                    break
            continue
        rows = (original.get("data") or {}).get("flights") or []
        matching = [row for row in rows if row.get("FlightNo", "").upper() == candidate
                    and str(row.get("FlightDeptimePlanDate", "")).startswith(day.isoformat())
                    and _route_matches(row, start_city, end_city)]
        if source == "manual":
            depart = dt.datetime.combine(day, dt.time(int(manual["depart_hour"]), int(manual["depart_minute"])))
            arrive = dt.datetime.combine(day, dt.time(int(manual["arrive_hour"]), int(manual["arrive_minute"])))
            if arrive <= depart:
                raise UiError("手动航班请填写同日且晚于起飞的到达时间，不自动换日")
            for key in ("from_city", "to_city", "from_code", "to_code"):
                if not str(manual.get(key, "")).strip():
                    raise UiError("手动航班必须填写起降机场及三字码")
            if not all(re.fullmatch(r"[A-Z]{3}", manual[key].strip().upper()) for key in ("from_code", "to_code")):
                raise UiError("机场三字码应为三个英文字母，例如 SHA、PKX")
            row = copy.deepcopy(matching[0]) if matching else {}
            row.update(FlightNo=candidate, FlightDep=manual["from_city"], FlightArr=manual["to_city"],
                FlightDepAirport=manual["from_city"], FlightArrAirport=manual["to_city"],
                FlightDepcode=manual["from_code"].strip().upper(), FlightArrcode=manual["to_code"].strip().upper(),
                FlightHTerminal=manual["from_terminal"], FlightTerminal=manual["to_terminal"],
                FlightDeptimePlanDate=depart.isoformat(" "), FFlightDeptimePlanDate=depart.isoformat(" "),
                FlightArrtimePlanDate=arrive.isoformat(" "), FFlightArrtimePlanDate=arrive.isoformat(" "),
                CheckinTable=manual["checkin_table"], org_timezone="28800", dst_timezone="28800")
            # 行李转盘卡必须有一个非空转盘号；手填行程的航班未必在测试接口里，
            # 让用户自己填一个，否则这一页永远出不来。
            if str(manual.get("baggage_no") or "").strip():
                row["BaggageID"] = str(manual["baggage_no"]).strip()
        elif matching and (original.get("data") or {}).get("status") == "SUCCESS":
            # 多航段时明确选择，避免把不同日期/中转段当成本班次。
            row = copy.deepcopy(matching[0])
            cancelled = is_cancelled(row)
            if cancelled:
                # 已取消的班次推下去手机侧不会确认抵达，必须换下一班。以前候选写死
                # 且不看取消状态，结果一直拿那趟被取消的航班推 PUSH，卡必然出不来。
                errors.append(f"{candidate} 当天已取消（{cancelled}），已自动改查下一班")
                continue
            try:
                depart = _time(row.get("FlightDeptimePlanDate"))
                arrive = _time(row.get("FlightArrtimePlanDate"))
            except UiError as exc:
                errors.append(f"{candidate}：{exc}")
                continue
        else:
            errors.append(candidate + " 无当日真实航班")
            continue
        if arrive <= depart:
            errors.append(candidate + " 计划到达时间不晚于出发时间")
            continue
        effective_depart = depart
        if phase == "delay":
            if production:
                boarding = str(row.get("BoardState") or "").strip().lower()
                if boarding in ("登机结束", "登机截止", "boarding closed", "boarding ended"):
                    errors.append(candidate + " 已结束登机，无法触发桌面延误提醒")
                    continue
                try:
                    effective_depart = _time(row.get("FlightDeptimeReadyDate"))
                except UiError:
                    errors.append(candidate + " 未公布预计起飞时间")
                    continue
                if effective_depart <= depart or not any(
                        text in str(row.get("FlightState") or "").lower() for text in ("延误", "delay")):
                    errors.append(candidate + " 未公布有效延误")
                    continue
            else:
                effective_depart += dt.timedelta(minutes=delay_minutes)
        if production and phase in ("baggage", "transfer"):
            try:
                arrive = _time(row.get("FlightArrtimeDate"))
            except UiError:
                errors.append(candidate + " 尚未发布实际抵达时间")
                continue
            if arrive <= depart:
                errors.append(candidate + " 实际抵达时间无效")
                continue
        if production and phase == "transfer":
            start = arrive + dt.timedelta(minutes=1)
        elif phase == "baggage":
            start = arrive - dt.timedelta(minutes=1)
        else:
            start = effective_depart - dt.timedelta(hours=lead_hours, minutes=1)
        if start.date() != (window_day or day):
            errors.append(candidate + " 提醒窗口不在手机当前日期")
            continue
        if (phase in ("baggage", "transfer") and not (production and phase == "transfer")
                and (arrive + dt.timedelta(minutes=6)).date() != (window_day or day)):
            errors.append(candidate + " 抵达后触发窗口不在手机当前日期")
            continue
        if records is not None and phase in ("checkin", "delay"):
            from app.domain.flight_state import checkin_blocker
            record = next((x for x in records if x.get("id") == candidate + "_" + day.isoformat()), None)
            reason = checkin_blocker(record, effective_depart, lead_hours)
            if reason:
                # 点击/关闭属于已消费状态，不能通过换航班绕过；晚入库只筛选业务候选。
                if number or (record and (record.get("closed") or record.get("infoT6Clicked") or record.get("infoT24Clicked"))):
                    raise UiError(candidate + "：" + reason)
                errors.append(candidate + "：" + reason)
                continue
        if phase == "baggage" and not str(row.get("BaggageID") or "").strip():
            if number:
                raise UiError(f"{candidate} 没有公布行李转盘号，请换一班或清空航班号自动查找")
            errors.append(f"{candidate} 未公布转盘号")
            continue
        if runner and phase == "delay":
            runner.log(f"航班搜索 · 采用 {candidate} {start_city or dep_key or '任意出发地'} → "
                       f"{end_city or arr_key or '任意目的地'}，计划 {depart:%H:%M}，"
                       + (f"正式环境已公布预计 {effective_depart:%H:%M}"
                          if production else f"测试环境模拟延误至 {effective_depart:%H:%M}"))
            runner.emit({"t": "flight_search", "status": "selected", "number": candidate,
                         "detail": (f"已公布延误至 {effective_depart:%H:%M}" if production
                                    else f"测试模拟延误至 {effective_depart:%H:%M}")})
        if production:
            return dict(query=query, row=row, depart=depart, effective_depart=effective_depart,
                        arrive=arrive, source=source, requested=number, skipped=errors,
                        dep_city=start_city or dep_key, arr_city=end_city or arr_key,
                        business_simulation=False, server_restored=False)
        payload = copy.deepcopy(original)
        payload.update(query)
        data = payload.setdefault("data", {})
        data.update(status="SUCCESS", dataUpdateSource="PUSH", dataSource="VARIFLIGHT")
        # 手填分支可能借用一班「已取消」的真实航班做底再覆盖字段，取消标记必须一起清掉，
        # 否则手机侧仍会看到 FlightCancelTime / FlightStateNum 而拒绝按计划态入库。
        row.update(FlightState="计划", FlightDeptimeDate="", FlightArrtimeDate="",
                   FlightDeptimeReadyDate="", FlightArrtimeReadyDate="", BoardState="",
                   FlightCancelTime=None, FlightStateNum=None)
        if phase == "delay":
            row.update(FlightState="延误", FlightDeptimeReadyDate=effective_depart.isoformat(" "),
                       FlightArrtimeReadyDate=(arrive + dt.timedelta(minutes=delay_minutes)).isoformat(" "))
        data["flights"] = [row]
        return dict(query=query, original=original, payload=payload, row=row, depart=depart,
                    arrive=arrive, effective_depart=effective_depart, source=source, requested=number, skipped=errors,
                    dep_city=start_city or dep_key, arr_city=end_city or arr_key,
                    business_simulation=True, server_restored=True)
    if unavailable:
        cloud = "正式云" if production else "测试云"
        scope = f"涉及 {len(origins)} 个出发城市，" if origins else ""
        raise UiError(f"{cloud} {day} 航班数据源暂不可用，{scope}{len(unavailable)} 个航班号无法核实。"
                      "时刻表只能提供计划班次，手机仍需云端核验才能出卡，请稍后重试。")
    tail = "可更换路线或指定真实航班号。" if production else "可更换路线或手动填写测试行程。"
    if production_delay:
        tail = ("未找到符合提醒窗口的已公布延误航班。正式环境没有可模拟的延误；"
                "请确认手机日期，或指定已公布延误的航班号。")
    if dep_key and arr_key and not errors:
        raise UiError(f"{dep_key} → {arr_key} 没有真实航班候选。{tail}")
    scope = f"{dep_key or '任意出发地'} → {arr_key or '任意目的地'}" if dep_key or arr_key else "上海及全国其他城市"
    hint = "；".join(errors[:8])
    if len(errors) > 8:
        hint += f"；共排除 {len(errors)} 个候选"
    raise UiError(f"{day} {scope}已排除 {len(errors)} 个候选，没有找到可用航班。{hint}。{tail}")


def _business(response):
    data = response.get("data") or {}
    return {key: data.get(key) for key in ("status", "dataUpdateSource", "flights")}


@contextmanager
def prepared_data(dev, r, *, day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60,
                  dep_city="", arr_city=""):
    if not _lock.acquire(blocking=False):
        raise UiError("另一个航班场景正在运行，请等待结束")
    try:
        production = True
        if production and phase == "transfer" and records is None:
            from app.domain.flight_state import read_trips

            records = read_trips(dev)
        r.step("查询正式环境真实航班" if production else "查询并保存测试环境航班原始数据")
        plan = prepare(day, number, source, lead_hours, manual, window_day, phase, records, delay_minutes,
                       dep_city, arr_city, runner=r, production=production)
        for reason in plan.get("skipped", [])[:8]:
            r.log("候选业务条件不满足，写短信前跳过：" + reason)
        r.ok(f"{plan['query']['flightNo']} {plan['depart']:%Y-%m-%d %H:%M}，"
             + ("采用真实接口航线/计划时间" if source == "query" else "采用手填测试行程"))
        if production:
            yield plan
            remember_flight(plan["dep_city"], plan["arr_city"], plan["query"]["flightNo"])
            return
        folder = state_dir() / "flight-api-recovery"
        folder.mkdir(parents=True, exist_ok=True)
        backup = folder / (uuid.uuid4().hex + ".json")
        recovery = dict(query=plan["query"], original=plan["original"], restored=False)
        backup.write_text(json.dumps(recovery, ensure_ascii=False, indent=2), encoding="utf-8")
        r.log(f"服务端恢复文件：{backup}")
        overridden = False
        try:
            r.step("准备测试 PUSH 与" + ("延误状态" if phase == "delay" else "计划状态") + "（仍由原规则判断出卡）")
            post("/internal/test-data/flight", plan["payload"])
            overridden = True
            actual = post("/api/flight/detail", plan["query"])
            if _business(actual) != _business(plan["payload"]):
                raise UiError("测试航班 PUSH 数据回读不一致，停止写短信")
            r.ok("PUSH、" + ("延误状态" if phase == "delay" else "计划状态") + "、航班号/日期已回读确认")
            yield plan
            # 走到这里说明这一班真的出卡了，记成这对城市对的「上次可用」，
            # 下次一键运行先试它；它以后被取消再自动换下一班。
            if (plan.get("source") == "query" and plan.get("dep_city")
                    and plan.get("arr_city")):
                # 只有自动查询选出来的班次才值得记：手填行程的航班号未必是这条
                # 城市对的真实班次，记下来会污染下次一键运行的首选。
                remember_flight(plan["dep_city"], plan["arr_city"], plan["query"]["flightNo"])
        finally:
            # 不调用 r.check：用户停止/失败后仍必须恢复，不随设备取消而跳过。
            needs_restore = overridden
            if not overridden:
                try:
                    actual = post("/api/flight/detail", plan["query"])
                    needs_restore = _business(actual) != _business(plan["original"])
                except Exception:  # 查询也失败时宁可尝试恢复
                    needs_restore = True
            if needs_restore:
                r.log("恢复本次覆盖前的服务端航班数据")
                restore = copy.deepcopy(plan["original"])
                restore.update(plan["query"])
                try:
                    post("/internal/test-data/flight", restore)
                    actual = post("/api/flight/detail", plan["query"])
                    if _business(actual) != _business(plan["original"]):
                        raise UiError("恢复后回读与原数据不一致")
                except Exception as exc:
                    raise UiError(f"服务端航班数据恢复失败，原始数据保存在 {backup}：{exc}") from exc
                recovery["restored"] = True
                backup.write_text(json.dumps(recovery, ensure_ascii=False, indent=2), encoding="utf-8")
                r.log("服务端原数据已恢复并回读确认；手机行程与频控保留")
            else:
                recovery["restored"] = True
                backup.write_text(json.dumps(recovery, ensure_ascii=False, indent=2), encoding="utf-8")
                r.log("测试 PUSH 写入失败，回读确认服务端原数据未被覆盖")
    finally:
        _lock.release()
