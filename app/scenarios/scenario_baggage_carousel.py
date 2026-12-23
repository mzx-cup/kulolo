r"""行李转盘卡片（baggage_carousel · 出行&快递服务组）。

卡片是谁发出的
--------------
TPK ``22568``（``com.transsion.atomicbrain.aitips.flightbaggage``），
intentId ``transsion.intent.aitips.AITIPS_Baggage_Carousel``。
渲染字段（TPK ``pages/index.json`` 的 ``@data/*``）：

    tvFlightNo / tvBaggageNo / tvBaggageLabel / tvFromCode / tvToCode /
    tvDepartsTime / tvArrivesTime

转盘号（``tvBaggageNo``）是卡上最大的字（20dp）；下面是「MU9191 / 12 /
行李转盘 / 15:00 17:25 / SHA PEK」这套排版。
中文 ``i18n/zh-CN.json`` 的 ``card_title`` 是「行李转盘」。

短信触发
--------
当前固件由 FlightService 的原生航班领域分支生成卡片，无需独立规则 JSON。
需要手机联网，以及有效的抵达状态和转盘号。正式环境使用实际业务数据。
测试环境可以模拟到达状态，结束时恢复测试接口数据。触发过程保留短信、行程、点击和频控。

采图与识别
----------
卡片本体 ``(639,238)-(1125,724)``（486x486）。真机实测中文第 1 屏就露、
英文第 7 屏、阿语第 7 屏。
"""

from __future__ import annotations

import app.scenarios.scenario_aviation_common as common
from app.devices.phone_ctl import Device, UiError  # noqa: F401
import copy
import datetime as dt
import time
import app.cards.card_probe as card_probe
import app.scenarios.scenario_flight as flight
import app.scenarios.scenario_flight_api as flight_api
from app.scenarios.scenario_birthday import Runner, device_date, set_system_datetime, ensure_home_before_confirm
from app.domain.trip_environment import ensure_fans_pipeline, ensure_prod_cloud, require_device_network
from app.devices.sms_mock import insert_sms, require_root

INTENT_ID = "transsion.intent.aitips.AITIPS_Baggage_Carousel"
SERVICE_ID = "22568"

DEFAULT_FLIGHT_NO = "MU9191"
DEFAULT_BAGGAGE_NO = "12"

# 三语文案，键名照抄 TPK 的 @data/*
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvBaggageNo": DEFAULT_BAGGAGE_NO,
        "tvBaggageLabel": "行李转盘",
        "tvFromCode": "SHA",
        "tvToCode": "PEK",
        "tvDepartsTime": "15:00",
        "tvArrivesTime": "17:25",
    },
    "en": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvBaggageNo": DEFAULT_BAGGAGE_NO,
        "tvBaggageLabel": "Baggage",
        "tvFromCode": "SHA",
        "tvToCode": "PEK",
        "tvDepartsTime": "15:00",
        "tvArrivesTime": "17:25",
    },
    "ar": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvBaggageNo": DEFAULT_BAGGAGE_NO,
        "tvBaggageLabel": "حزام الأمتعة",
        "tvFromCode": "SHA",
        "tvToCode": "PEK",
        "tvDepartsTime": "15:00",
        "tvArrivesTime": "17:25",
    },
}

# 桌面识别关键词（中/英/阿）。main.py 的场景注册表直接引用。
CARD_KEYWORDS = (
    "行李转盘", "转盘",
    "Baggage",
    "حزام الأمتعة", "الأمتعة",
    DEFAULT_FLIGHT_NO,
)

CARD_TITLE = "行李转盘卡片"


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。"""
    return dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))


def run(dev: Device | None = None, emit=None, *, wait_sec: int = 120,
        flight_no: str = "", travel_date: str = "", sms_writer: str = "auto", mode: str = "sms",
        dep_city: str = "", arr_city: str = "", flight_source: str = "query",
        depart_hour: int = flight.DEFAULT_DEPART_HOUR,
        depart_minute: int = flight.DEFAULT_DEPART_MINUTE,
        arrive_hour: int = flight.DEFAULT_ARRIVE_HOUR,
        arrive_minute: int = flight.DEFAULT_ARRIVE_MINUTE,
        from_city: str = flight.DEFAULT_FROM_CITY,
        from_code: str = "SHA",
        from_terminal: str = flight.DEFAULT_FROM_TERMINAL,
        to_city: str = flight.DEFAULT_TO_CITY,
        to_code: str = "PKX",
        to_terminal: str = flight.DEFAULT_TO_TERMINAL,
        checkin_table: str = "C03-D07",
        baggage_no: str = "",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """短信 → 航班感知 → 同日到达 → 原生转盘分支；不清缓存/直投。

    flight_source="query"（默认）按 dep_city → arr_city 自动挑真实班次，遇到
    已取消或没公布转盘号的班次自动顺延下一班；"manual" 用用户手填的航班号 +
    航线/起降时刻（接口查不到那趟也能造计划），转盘号仍要真实接口给出。
    """
    if mode not in ("sms", "auto", "real"):
        raise UiError("行李转盘已改为短信触发，不支持回退直投")
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    r.preserve_frequency = True
    dev.log = r.log
    require_root(dev)
    require_device_network(dev, r, test_cloud=False)
    ensure_fans_pipeline(dev, r)
    ensure_prod_cloud(dev, r)
    day = device_date(dev)
    if travel_date and dt.date.fromisoformat(travel_date) != day:
        raise UiError("不自动换日，请使用手机当前测试日期")
    flight_source = (flight_source or "query").strip().lower()
    if flight_source not in ("query", "manual"):
        raise UiError("航班信息来源只能是自动查询（query）或手动填写（manual）")
    if flight_source == "manual" and not (flight_no or "").strip():
        raise UiError("手动填写航班信息时必须填航班号（例如 MU9191）；"
                      "只有「自动查询真实航班」才能留空由候选池挑选")
    manual = dict(from_city=from_city, from_terminal=from_terminal,
                  to_city=to_city, to_terminal=to_terminal,
                  from_code=from_code, to_code=to_code,
                  depart_hour=depart_hour, depart_minute=depart_minute,
                  arrive_hour=arrive_hour, arrive_minute=arrive_minute,
                  checkin_table=checkin_table, baggage_no=baggage_no)
    with flight_api.prepared_data(dev, r, day=day, number=flight_no, source=flight_source,
                                 lead_hours=0, manual=manual, window_day=day, phase="baggage",
                                 dep_city=dep_city, arr_city=arr_city) as plan:
        depart, arrive, row = plan["depart"], plan["arrive"], plan["row"]
        # 该固件计划态临近/过起飞节点约5分钟轮询一次；跨到到达后6分钟，
        # 让原生轮询自然拉取到达状态，不手工调用提取或发布接口。
        trigger = arrive + dt.timedelta(minutes=6)
        if trigger.date() != day:
            raise UiError("到达后窗口跨日，停止触发，不调整手机日期")
        number = plan["query"]["flightNo"]
        baggage = str(row["BaggageID"])
        write_at = arrive - dt.timedelta(minutes=1)
        r.step(f"在 {write_at:%H:%M} 写入航班短信（保留行程和频控）")
        set_system_datetime(dev, r, day, write_at.hour, write_at.minute)
        dev.shell("logcat -c")
        text = flight._sms_body(number, row.get("FlightDepAirport") or row.get("FlightDep", ""),
            row.get("FlightHTerminal") or "", row.get("FlightArrAirport") or row.get("FlightArr", ""),
            row.get("FlightTerminal") or "", depart)
        insert_sms(dev, r, sender=flight.DEFAULT_SENDER, body=text, writer=sms_writer)
        if plan["business_simulation"]:
            r.step("等待手机感知到航班并采纳计划态 PUSH")
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                r.check()
                logs = dev.shell("logcat -d -s TAB.FlightApi:V TAB.FlightService:V")
                if "source=PUSH" in logs:
                    break
                time.sleep(1)
            else:
                raise UiError("短信已写入，手机尚未采纳航班 PUSH；不直投、不清缓存。\n" + logs[-1800:])
            # 改服务端业务状态，既不直接投卡，也不写手机 FlightStore。
            arrived = copy.deepcopy(plan["payload"])
            arrived_row = arrived["data"]["flights"][0]
            arrived_row.update(FlightState="到达", FlightDeptimeDate=depart.isoformat(" "),
                               FlightArrtimeDate=arrive.isoformat(" "))
            r.step(f"准备已到达状态和真实转盘号 {baggage}，调至 {trigger:%H:%M}")
            flight_api.post("/internal/test-data/flight", arrived)
            if flight_api._business(flight_api.post("/api/flight/detail", plan["query"])) != flight_api._business(arrived):
                raise UiError("已到达/转盘业务数据回读不一致")
        set_system_datetime(dev, r, day, trigger.hour, trigger.minute)
        ensure_home_before_confirm(dev, r)
        r.step("等待原生航班规则生成行李转盘卡")
        deadline = time.monotonic() + max(60, int(wait_sec))
        hit = None
        while time.monotonic() < deadline:
            r.check()
            candidate = card_probe.find_card_fast(dev, (number,), log=r.log)
            texts = " / ".join(candidate.texts) if candidate else ""
            if candidate and baggage in texts and any(w in texts.lower() for w in ("行李", "baggage", "الأمتعة")):
                hit = candidate
                break
            time.sleep(1)
        if hit is None:
            logs = dev.shell("logcat -d | grep -E 'TAB.Flight|AITIPS_Baggage|filter by' | grep -v adbd | tail -40")
            raise UiError("未识别本航班行李转盘卡，保留频控，不回退直投。\n" + logs[-3000:])
        r.pre_hit = hit
        r.shot(CARD_TITLE)
        if not r.confirm():
            raise UiError("行李转盘卡入库确认失败")
    if flight_source == "manual":
        source_text = f"手填行程 {from_city} → {to_city}"
    else:
        source_text = f"按 {plan['dep_city'] or row.get('FlightDep', '')} → {plan['arr_city'] or row.get('FlightArr', '')} 自动搜到真实航班"
    return dict(ok=True, mode="sms", path="sms", flight_no=number, baggage_no=baggage,
                flight_source=flight_source,
                business_simulation=plan["business_simulation"], server_restored=plan["server_restored"], card_text=" / ".join(hit.texts),
                summary=f"{source_text} {number}，短信感知触发转盘 {baggage}；"
                        f"服务端原数据已恢复，保留设备频控")


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="行李转盘卡片（短信感知）")
    ap.add_argument("--wait-sec", type=int, default=common.MOCK_WATCH_SEC)
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填")
    ns = ap.parse_args()

    dev = None
    if ns.serial:
        from app.devices.phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    from app.scenarios.scenario_birthday import _cli_emit
    try:
        print("\n完成：", run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
