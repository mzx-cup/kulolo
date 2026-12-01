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
需要手机联网、测试环境、可采纳的 PUSH、ARRIVED 状态及非空 BaggageID。
先以计划态写入航班短信，再准备已到达状态并同日调至到达后，等待自然处理。
结束或失败均恢复测试接口原数据，保留短信、行程、点击和频控，不回退直投。

采图与识别
----------
卡片本体 ``(639,238)-(1125,724)``（486x486）。真机实测中文第 1 屏就露、
英文第 7 屏、阿语第 7 屏。
"""

from __future__ import annotations

import scenario_aviation_common as common
from phone_ctl import Device, UiError  # noqa: F401
import copy
import datetime as dt
import time
import card_probe
import scenario_flight as flight
import scenario_flight_api as flight_api
from scenario_birthday import Runner, device_date, set_system_datetime, ensure_home_before_confirm
from trip_environment import ensure_fans_pipeline, ensure_test_environment, require_device_network
from sms_mock import insert_sms, require_root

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
        flight_no: str = "FM9103", travel_date: str = "", sms_writer: str = "auto", mode: str = "sms",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """短信 → 航班感知 → 同日到达 → 原生转盘分支；不清缓存/直投。"""
    if mode not in ("sms", "auto", "real"):
        raise UiError("行李转盘已改为短信触发，不支持回退直投")
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    r.preserve_frequency = True
    dev.log = r.log
    require_root(dev)
    require_device_network(dev, r)
    ensure_fans_pipeline(dev, r)
    day = device_date(dev)
    if travel_date and dt.date.fromisoformat(travel_date) != day:
        raise UiError("不自动换日，请使用手机当前测试日期")
    ensure_test_environment(dev, r)
    with flight_api.prepared_data(dev, r, day=day, number=flight_no, source="query",
                                 lead_hours=0, manual={}, window_day=day, phase="baggage") as plan:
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
    return dict(ok=True, mode="sms", path="sms", flight_no=number, baggage_no=baggage,
                business_simulation=True, server_restored=True, card_text=" / ".join(hit.texts),
                summary=f"短信感知触发 {number} 行李转盘 {baggage}；服务端原数据已恢复，保留设备频控")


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
        from phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    from scenario_birthday import _cli_emit
    try:
        print("\n完成：", run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
