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

from phone_ctl import UiError
from runtime_paths import state_dir

BASE_URL = "https://test-os-atomic.transsion-os.com"
_lock = threading.Lock()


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


def prepare(day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60):
    if source not in ("query", "manual"):
        raise UiError("航班信息来源只能是自动查询或手动填写")
    number = number.strip().upper()
    if number and not re.fullmatch(r"(?:[A-Z]{2,3}\d{2,4}|\d[A-Z]\d{3,4})", number):
        raise UiError("航班号格式无效，例如 FM9101")
    if source == "manual" and not number:
        raise UiError("手动填写必须提供航班号")
    # 留空才选默认候选；指定航班未出卡时绝不换航班重试。
    candidates = [number] if number else ["FM9101", "MU5137", "MU5189"]
    errors = []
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
        elif matching and (original.get("data") or {}).get("status") == "SUCCESS":
            # 多航段时明确选择，避免把不同日期/中转段当成本班次。
            row = copy.deepcopy(matching[0])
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
        row.update(FlightState="计划", FlightDeptimeDate="", FlightArrtimeDate="",
                   FlightDeptimeReadyDate="", FlightArrtimeReadyDate="", BoardState="")
        if phase == "delay":
            row.update(FlightState="延误", FlightDeptimeReadyDate=effective_depart.isoformat(" "),
                       FlightArrtimeReadyDate=(arrive + dt.timedelta(minutes=delay_minutes)).isoformat(" "))
        if phase == "baggage" and not str(row.get("BaggageID") or "").strip():
            raise UiError("真实航班接口没有行李转盘号，无法验证行李转盘卡，请填写已公布转盘号的航班")
        data["flights"] = [row]
        return dict(query=query, original=original, payload=payload, row=row, depart=depart,
                    arrive=arrive, source=source, skipped=errors)
    raise UiError("；".join(errors) or "没有找到可用航班")


def _business(response):
    data = response.get("data") or {}
    return {key: data.get(key) for key in ("status", "dataUpdateSource", "flights")}


@contextmanager
def prepared_data(dev, r, *, day, number, source, lead_hours, manual, window_day=None, phase="checkin", records=None, delay_minutes=60):
    if not _lock.acquire(blocking=False):
        raise UiError("另一个航班测试正在准备/恢复服务端数据，请等待结束")
    try:
        # 只读环境断言；生产环境不得覆盖测试业务或继续写短信。
        env = dev.shell("content call --uri content://com.transsion.atomic.client.channel.provider --method getCloudEnv")
        if "cloud_environment_type=1" not in env:
            raise UiError("手机未确认使用测试环境，已停止航班数据准备")
        r.step("查询并保存航班原始数据")
        plan = prepare(day, number, source, lead_hours, manual, window_day, phase, records, delay_minutes)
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
