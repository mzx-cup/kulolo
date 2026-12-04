"""航班测试业务数据事务：查询/手填 → PUSH 计划态 → 原样恢复。"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import threading
import urllib.request
import uuid
from contextlib import contextmanager

import flight_routes
from phone_ctl import UiError
from runtime_paths import state_dir

BASE_URL = "https://test-os-atomic.transsion-os.com"
_lock = threading.Lock()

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

# 接口只支持按航班号查询，没有「按城市/时间搜航班」的入参（不带 flightNo 直接 400），
# 所以「自动找一班能出的」只能靠一个候选池逐个查。池子按「上海→北京、当天有真实
# 计划时刻」挑，留空时按顺序挑第一个可用的；用户填了航班号时先试它，取消/没有
# 当日航班再顺着池子找下一班。
DEFAULT_CANDIDATES = ("FM9101", "MU5137", "MU5189", "HO1251",
                      "CA1502", "FM9103", "MU5101", "CA1858")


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


def post(path, body):
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("FLIGHT_TEST_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else "Bearer " + token
    request = urllib.request.Request(BASE_URL + path, method="POST", headers=headers,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"))
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            result = json.load(response)
    except (OSError, ValueError) as exc:
        raise UiError(f"航班测试接口 {path} 请求失败：{exc}") from exc
    if not isinstance(result, dict) or result.get("code") != 0:
        raise UiError(f"航班测试接口 {path} 返回失败：{str(result)[:400]}")
    return result


def _time(value):
    try:
        return dt.datetime.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise UiError(f"接口计划起降时间无效：{value}") from exc


def prepare(day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60,
            dep_city="", arr_city=""):
    if source not in ("query", "manual"):
        raise UiError("航班信息来源只能是自动查询或手动填写")
    number = number.strip().upper()
    if number and not re.fullmatch(r"(?:[A-Z]{2,3}\d{2,4}|\d[A-Z]\d{3,4})", number):
        raise UiError("航班号格式无效，例如 FM9101")
    if source == "manual" and not number:
        raise UiError("手动填写必须提供航班号")
    # 手动填写时只用用户给的航班号；自动查询时按「出发城市→到达城市」从离线索引
    # 里取候选（接口没有按城市搜班次的入参，只能这么补）。同城对上次成功的那班
    # 排最前，它被取消/停飞就顺延到下一班 —— 这既满足「下次一键运行自动换航班」，
    # 也不会永远钉在上海→北京那几条写死的候选上。
    errors = []
    dep_key = flight_routes.normalize_city(dep_city) if dep_city else ""
    arr_key = flight_routes.normalize_city(arr_city) if arr_city else ""
    if source == "manual":
        candidates = [number]
    else:
        pool = []
        clock = {}
        if dep_key and arr_key:
            pool = []
            for row in flight_routes.candidates(dep_key, arr_key):
                pool.append(row["no"])
                clock[row["no"]] = (row.get("dep_t") or "", row.get("arr_t") or "")
            # 班次按起飞时刻排序，直接取第一条会拿到 06:25 这种早班，把手机时间
            # 推到凌晨 00:24 去等卡。优先挑「提醒窗口落在 08:00~22:00」的班次，
            # 找不到再退回原顺序（凌晨也能出卡，只是不便于观察）。
            def _daytime(number, phase=phase, lead=lead_hours, clock=clock):
                dep_t, arr_t = clock.get(number, ("", ""))
                text = arr_t if phase == "baggage" else dep_t
                try:
                    hour = int(text.split(":")[0])
                except (ValueError, IndexError):
                    return 2
                if phase != "baggage":
                    hour = (hour - int(lead)) % 24
                return 0 if 8 <= hour < 22 else 1
            pool.sort(key=_daytime)
            if not pool:
                # 用户明确指定了城市对就不能偷偷飞回默认的上海→北京：那样卡面
                # 城市对跟他填的完全不符。重庆→成都这种没有航班的线路直接说清楚。
                raise UiError(f"{dep_key}→{arr_key} 没有真实航班（离线班次表里没有这条城市对）。"
                              f"这两个城市之间可能只能坐火车，请换一对城市，或把「航班信息」改成「手动填写测试行程」")
        if not pool:
            pool = list(DEFAULT_CANDIDATES)
        candidates = []
        if number:
            candidates.append(number)
        remembered = last_flight(dep_key, arr_key) if dep_key and arr_key else ""
        if remembered:
            candidates.append(remembered)
        candidates.extend(x for x in pool if x != number and x != remembered)
        seen = set()
        candidates = [x for x in candidates if not (x in seen or seen.add(x))]
    for candidate in candidates:
        query = {"flightNo": candidate, "flightDate": day.isoformat()}
        original = post("/api/flight/detail", query)
        rows = (original.get("data") or {}).get("flights") or []
        matching = [row for row in rows if row.get("FlightNo", "").upper() == candidate
                    and str(row.get("FlightDeptimePlanDate", "")).startswith(day.isoformat())]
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
            depart = _time(row.get("FlightDeptimePlanDate"))
            arrive = _time(row.get("FlightArrtimePlanDate"))
        else:
            errors.append(candidate + " 无当日真实航班")
            continue
        effective_depart = depart + dt.timedelta(minutes=delay_minutes if phase == "delay" else 0)
        start = (arrive - dt.timedelta(minutes=1) if phase == "baggage"
                 else effective_depart - dt.timedelta(hours=lead_hours, minutes=1))
        if start.date() != (window_day or day):
            errors.append(candidate + " 提醒窗口不在手机当前测试日")
            continue
        if records is not None and phase in ("checkin", "delay"):
            from flight_state import checkin_blocker
            record = next((x for x in records if x.get("id") == candidate + "_" + day.isoformat()), None)
            reason = checkin_blocker(record, effective_depart, lead_hours)
            if reason:
                # 点击/关闭属于已消费状态，不能通过换航班绕过；晚入库只筛选业务候选。
                if number or (record and (record.get("closed") or record.get("infoT6Clicked") or record.get("infoT24Clicked"))):
                    raise UiError(candidate + "：" + reason)
                errors.append(candidate + "：" + reason)
                continue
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
        if phase == "baggage" and not str(row.get("BaggageID") or "").strip():
            # 转盘号只在部分航班上公布。自动查询时不能因为第一班没公布就整条
            # 线路失败 —— 继续试候选池里的下一班；用户点名要的航班才直接报错。
            if number:
                if source == "manual":
                    raise UiError(f"手填行程 {candidate} 接口里没有行李转盘号，"
                                  "请把「转盘号（手填）」也填上（例如 12）")
                raise UiError(f"{candidate} 真实航班接口没有行李转盘号，无法验证行李转盘卡，"
                              "请换一班已公布转盘号的航班，或清空航班号让系统自动挑")
            errors.append(f"{candidate} 接口没有公布行李转盘号，已试下一班")
            continue
        data["flights"] = [row]
        return dict(query=query, original=original, payload=payload, row=row, depart=depart,
                    arrive=arrive, source=source, requested=number, skipped=errors,
                    dep_city=dep_key, arr_city=arr_key)
    hint = ("；".join(errors) or "接口没有返回当天的真实航班")
    if dep_key and arr_key:
        hint += f"。{dep_key}→{arr_key} 当天没有可用航班（已排除取消的班次）；可以换一对城市，或把「航班信息」改成「手动填写测试行程」"
    else:
        hint += ("。测试接口只能按航班号逐个查询，不能按城市/时间搜班次；"
                 "候选池里当天没有可用航班时，请把「航班信息」改成「手动填写测试行程」自己指定航线时间")
    raise UiError("没有找到可用航班：" + hint)


def _business(response):
    data = response.get("data") or {}
    return {key: data.get(key) for key in ("status", "dataUpdateSource", "flights")}


@contextmanager
def prepared_data(dev, r, *, day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60,
                  dep_city="", arr_city=""):
    if not _lock.acquire(blocking=False):
        raise UiError("另一个航班测试正在准备/恢复服务端数据，请等待结束")
    try:
        # 只读环境断言；生产环境不得覆盖测试业务或继续写短信。
        env = dev.shell("content call --uri content://com.transsion.atomic.client.channel.provider --method getCloudEnv")
        if "cloud_environment_type=1" not in env:
            raise UiError("手机未确认使用测试环境，已停止航班数据准备")
        r.step("查询并保存航班原始数据")
        plan = prepare(day, number, source, lead_hours, manual, window_day, phase, records, delay_minutes,
                      dep_city, arr_city)
        for reason in plan.get("skipped", []):
            r.log("候选业务条件不满足，写短信前跳过：" + reason)
        r.ok(f"{plan['query']['flightNo']} {plan['depart']:%Y-%m-%d %H:%M}，"
             + ("采用真实接口航线/计划时间" if source == "query" else "采用手填测试行程"))
        folder = state_dir() / "flight-api-recovery"
        folder.mkdir(parents=True, exist_ok=True)
        backup = folder / (uuid.uuid4().hex + ".json")
        recovery = dict(query=plan["query"], original=plan["original"], restored=False)
        backup.write_text(json.dumps(recovery, ensure_ascii=False, indent=2), encoding="utf-8")
        r.log(f"服务端恢复文件：{backup}")
        try:
            r.step("准备测试 PUSH 与" + ("延误状态" if phase == "delay" else "计划状态") + "（仍由原规则判断出卡）")
            post("/internal/test-data/flight", plan["payload"])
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
    finally:
        _lock.release()
