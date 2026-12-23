r"""接驳建议卡片（transfer_ride · 出行&快递服务组）。

卡片是谁发出的
--------------
TPK ``40503``（``com.transsion.atomicbrain.aitips.flightshuttle``），
intentId ``transsion.intent.aitips.AITIPS_Transfer_Ride``。
渲染字段（TPK ``pages/index.json`` 的 ``@data/*``）：

    tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel

卡片底部是「打车」与「公交地铁」两个并排方块按钮（各带车/地铁图标）。
TPK 里其实有**三套 page**：

    pages/index.json             打车 + 公交都显示
    pages/index_taxi_only.json   把 tvTransitLabel 的 visibility 设成 gone
    pages/index_transit_only.json 把 tvTaxiLabel 的 visibility 设成 gone

真实链路会按可用情况挑其中一套；直投时统一走 ``index.json``（两个都显示），
素材就是这么采的。中文 ``i18n/zh-CN.json``：``card_title:"接驳建议"``、
``flight_arrived:"航班已抵达"``、``choose_transfer:"可选择适合你的接驳方式"``、
``taxi:"打车"``、``transit:"公交地铁"``；英文 ``Shuttle`` / ``Ride-Hailing`` /
``Transit``。

规则与门槛
----------
``assets/rule/AITIPS_Transfer_Ride.json``：

    "rule_id": "10100", "active_abilities": [62], "abilities": [62],
    "logic_type": "AND", "conflict_policy": "DROP",
    "rule_constraints": [
      {"ability": 62, "description": "transfer ride empty ability",
       "logic": "EQUAL", "value_type": "Int", "values": ["0"]}
    ]

只有一个恒满足的空条件 —— 但这条规则**只在 FlightManager 确认航班已抵达后才发出**；
单纯把系统时间拨到到达时间不能伪造这个状态。FANS ROM 只是该真实链路的必要前置。
``TransferRideIntent``（classes4.dex）本身不含 ``IS_FANS_ROM`` 引用，
所以直投不受影响。

采图与识别
----------
卡片本体 ``(639,238)-(1125,724)``（486x486）。真机实测中文第 7 屏、
英文第 7 屏、阿语第 6/7 屏。
"""

from __future__ import annotations

import copy
import datetime as dt
import time

import app.cards.card_probe as card_probe
import app.scenarios.scenario_aviation_common as common
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_flight_api as flight_api
import app.devices.transfer_apps as transfer_apps
from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import (Runner, device_date, ensure_home_before_confirm,
                                set_system_datetime)
from app.devices.sms_mock import insert_sms, require_root
from app.domain.trip_environment import ensure_fans_pipeline, ensure_prod_cloud, require_device_network

INTENT_ID = "transsion.intent.aitips.AITIPS_Transfer_Ride"
SERVICE_ID = "40503"

# 三语文案，键名照抄 TPK 的 @data/*
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "接驳建议",
        "tvSubtitle": "航班已抵达，可选择适合你的接驳方式",
        "tvTaxiLabel": "打车",
        "tvTransitLabel": "公交地铁",
    },
    "en": {
        "tvTitle": "Shuttle",
        "tvSubtitle": "Flight arrived. Pick a transfer.",
        "tvTaxiLabel": "Taxi",
        "tvTransitLabel": "Transit",
    },
    "ar": {
        "tvTitle": "توصية النقل",
        "tvSubtitle": "اختر وسيلة النقل",
        "tvTaxiLabel": "سيارة أجرة",
        "tvTransitLabel": "النقل العام",
    },
}

# 桌面识别关键词（中/英/阿）。main.py 的场景注册表直接引用。
# 注意阿语只取标题与两个按钮词 —— 副标题太长，换一次文案就认不出来了。
CARD_KEYWORDS = (
    "航班已抵达", "接驳建议", "打车", "公交地铁",
    "Shuttle", "Taxi", "Transit",
    "توصية النقل", "سيارة أجرة", "النقل العام",
)

CARD_TITLE = "接驳建议卡片"

# 真实链路只认标题级文案：按钮词「打车/公交地铁」在别的出行卡里也常见，
# 拿它们当命中条件会把别人的卡当成接驳卡截图入库。
# 注意真实卡片的标题是 TPK 的 flight_arrived「航班已抵达」，不是 card_title
# 「接驳建议」——后者只有直投（我们填 tvTitle）时才出现。2026-12-01 真机实测：
# 原生抵达卡渲染成「航班已抵达 / 可选择适合你的接驳方式 / 打车 / 公交地铁」，
# 只按「接驳建议」找永远命中不了。
# ⚠ 阿语串「توصية النقل」只在 mock 直投时出现；真实链路阿语系统回退英文
# （TPK 40503 的 i18n 只有 en-US / zh-CN），命中靠 "Flight Arrived" / "Shuttle"。
PROBE_KEYWORDS = ("航班已抵达", "接驳建议", "Flight Arrived", "Shuttle", "توصية النقل")

# 先按值机窗口把航班写进手机行程，再把服务端业务状态改成「到达」，
# 让 FlightManager 自己确认抵达 —— 规则 10100 只在这个状态之后才发卡。
LEAD_HOURS = 6
ARRIVE_OFFSET_MIN = 6

# 短信写进去之后，固件还要自己跑一轮 queryOnce 才把这条 PUSH 采纳成行程。
# 首轮经常先拿到 QUERY 数据被判 Stale，要等它重查 —— 40 秒窗口实测不够。
PUSH_WATCH_SEC = 75


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。"""
    return dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))


def _manual(*, from_city: str, from_code: str, from_terminal: str, to_city: str,
            to_code: str, to_terminal: str, checkin_table: str, depart_hour: int,
            depart_minute: int, arrive_hour: int, arrive_minute: int) -> dict:
    return dict(from_city=from_city, from_terminal=from_terminal, to_city=to_city,
                to_terminal=to_terminal, from_code=from_code, to_code=to_code,
                depart_hour=depart_hour, depart_minute=depart_minute,
                arrive_hour=arrive_hour, arrive_minute=arrive_minute,
                checkin_table=checkin_table)


def _find_arrival_card(dev, r, number, deadline):
    """同航班转盘可证明抵达流程已执行，继续翻找接驳卡以便优先入库。"""
    keywords = (*PROBE_KEYWORDS, number)
    while time.monotonic() < deadline:
        r.check()
        hit = card_probe.find_card_fast(dev, keywords, log=r.log)
        if hit:
            if card_probe.match_any(hit.texts, PROBE_KEYWORDS):
                return hit, None
            # 航班号也会出现在其他出行卡上，且子串可能命中更长的航班号。
            if (number in [t.strip().upper() for t in hit.texts]
                    and card_probe.match_any(hit.texts, ("行李转盘", "Baggage", "الأمتعة"))):
                r.log(f"已识别 {number} 行李转盘，继续查找接驳卡")
                r.check()
                transfer = card_probe.find_card_fast(dev, PROBE_KEYWORDS, log=r.log)
                return transfer, hit
            keywords = PROBE_KEYWORDS
        time.sleep(1)
    return None, None


def _run_real(dev: Device, r: Runner, *, page: str, wait_sec: int, flight_no: str,
              flight_source: str, manual: dict, sms_writer: str,
              dep_city: str = "", arr_city: str = "") -> dict:
    """短信 -> 计划态 PUSH -> 到达态 PUSH -> 调时等原生接驳卡。

    和行李转盘（scenario_baggage_carousel）同一套骨架：短信只负责把行程写进
    手机，正式环境按实际抵达状态运行。
    """
    number = ""
    hit = None
    with flight_api.prepared_data(dev, r, day=device_date(dev), number=flight_no,
                                 source=flight_source, lead_hours=LEAD_HOURS, manual=manual,
                                 window_day=device_date(dev), phase="transfer",
                                 dep_city=dep_city, arr_city=arr_city) as plan:
        number, depart, arrive, row = (plan["query"]["flightNo"], plan["depart"],
                                       plan["arrive"], plan["row"])
        simulated = plan["business_simulation"]
        trigger = arrive + dt.timedelta(minutes=ARRIVE_OFFSET_MIN if simulated else 1)
        if trigger.date() != device_date(dev):
            raise UiError("到达后窗口跨日，停止触发，不调整手机日期")
        # 正式接口已经是抵达态。入库时就进入真实抵达窗口，让原生状态机在
        # 到达节点处理这条 PUSH，避免在起飞前接收抵达态后跨过整个行程。
        write_at = depart - dt.timedelta(hours=LEAD_HOURS, minutes=1) if simulated else trigger
        r.step(f"在 {write_at:%H:%M} 写入航班短信（保留行程和频控）")
        set_system_datetime(dev, r, write_at.date(), write_at.hour, write_at.minute)
        dev.shell("logcat -c")
        text = scenario_flight._sms_body(
            number, row.get("FlightDepAirport") or row.get("FlightDep", ""),
            row.get("FlightHTerminal") or "", row.get("FlightArrAirport") or row.get("FlightArr", ""),
            row.get("FlightTerminal") or "", depart)
        insert_sms(dev, r, sender=scenario_flight.DEFAULT_SENDER, body=text, writer=sms_writer)
        if simulated:
            r.step("等待手机感知到航班并采纳计划态 PUSH")
            # 窗口给足 75 秒起：固件收到短信后先自己 queryOnce 一次，偶尔会先拿到一版
            # QUERY 数据并判 Stale(source=QUERY) 拒收，隔十几秒重查才接纳 PUSH。
            # 只等 40 秒时实测会误报「尚未采纳航班 PUSH」（2026-12-01 真机）。
            deadline = time.monotonic() + PUSH_WATCH_SEC
            logs = ""
            refreshed = False
            while time.monotonic() < deadline:
                r.check()
                logs = dev.shell("logcat -d -s TAB.FlightApi:V TAB.FlightService:V")
                if "source=PUSH" in logs:
                    break
                # 被判 Stale 说明这一轮读到的不是我们写的 PUSH：把计划态覆盖再写一次刷 TTL。
                if not refreshed and "Stale(source=QUERY)" in logs:
                    flight_api.post("/internal/test-data/flight", plan["payload"])
                    refreshed = True
                time.sleep(1)
            else:
                raise UiError("短信已写入，手机尚未采纳航班 PUSH；不直投、不清缓存。\n"
                              + scenario_flight._sms_failure_hint(logs) + "\n" + logs[-1800:])
            # 必须等手机先把计划态行程记下来，再改服务端状态：先改的话短信里那条
            # 计划航班已经「到达」，新行程不会被登记，抵达规则也就不触发。
            arrived = copy.deepcopy(plan["payload"])
            arrived["data"]["flights"][0].update(
                FlightState="到达", FlightDeptimeDate=depart.isoformat(" "),
                FlightArrtimeDate=arrive.isoformat(" "))
            r.step(f"准备已到达状态，调至 {trigger:%H:%M}")
            flight_api.post("/internal/test-data/flight", arrived)
            if flight_api._business(flight_api.post("/api/flight/detail", plan["query"])) != flight_api._business(arrived):
                raise UiError("已到达业务数据回读不一致")
            set_system_datetime(dev, r, trigger.date(), trigger.hour, trigger.minute)
        ensure_home_before_confirm(dev, r)
        r.step("等待原生抵达规则生成接驳建议卡")
        deadline = time.monotonic() + max(60, int(wait_sec))
        hit, baggage = _find_arrival_card(dev, r, number, deadline)
        if hit is None and baggage is None:
            logs = dev.shell("logcat -d | grep -E 'TAB.Flight|AITIPS_Transfer|TransferRide|filter by'"
                             " | grep -v adbd | tail -40")
            raise UiError("未识别本航班的抵达接驳卡，保留频控，不回退直投。\n" + logs[-3000:])
        if hit:
            r.pre_hit = hit
            r.shot(CARD_TITLE)
            if not r.confirm():
                raise UiError("接驳建议卡入库确认失败")
            summary = f"{number} 抵达后由原生规则发出接驳建议卡；保留设备频控"
        else:
            summary = f"{number} 抵达流程已完成，已看到行李转盘，未识别到接驳卡"
            r.ok(summary)
    return dict(ok=True, mode="real", path="sms", page_used=page, flight_no=number,
                flight_source=flight_source, depart_at=depart.strftime("%Y-%m-%d %H:%M"),
                arrive_at=arrive.strftime("%Y-%m-%d %H:%M"), business_simulation=plan["business_simulation"],
                server_restored=plan["server_restored"], card_text=" / ".join((hit or baggage).texts),
                detected_card="transfer_ride" if hit else "baggage_carousel", summary=summary)


def run(dev: Device | None = None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        mode: str = "mock",
        trigger_app: str = "", drop_other: str = "1",
        flight_no: str = "", travel_date: str = "", flight_source: str = "query",
        sms_writer: str = "auto",
        depart_hour: int = scenario_flight.DEFAULT_DEPART_HOUR,
        depart_minute: int = scenario_flight.DEFAULT_DEPART_MINUTE,
        arrive_hour: int = scenario_flight.DEFAULT_ARRIVE_HOUR,
        arrive_minute: int = scenario_flight.DEFAULT_ARRIVE_MINUTE,
        from_city: str = scenario_flight.DEFAULT_FROM_CITY,
        from_code: str = "SHA", from_terminal: str = scenario_flight.DEFAULT_FROM_TERMINAL,
        to_city: str = scenario_flight.DEFAULT_TO_CITY, to_code: str = "PKX",
        to_terminal: str = scenario_flight.DEFAULT_TO_TERMINAL,
        checkin_table: str = "C03-D07",
        dep_city: str = "", arr_city: str = "",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """trigger_app 决定这次打印哪一页、以及要不要动设备上的 App：

      ""       自动 —— 按设备现状选页（都不装时画两按钮的首页）
      "both"   两个都装 -> index.json
      "didi"   只要滴滴 -> index_taxi_only.json（底部只剩打车）
      "alipay" 只要支付宝 -> index_transit_only.json（底部只剩公交地铁）
      "none"   都不装 -> index.json，但点按钮不会有反应（用户看到的现场）
    drop_other="0" 时，只装不改动另一个 App。

    mode="real"/"sms" 走真实链路：航班号/航线可自动查询也可手填，短信只负责把
    行程写进手机，正式环境使用实际抵达时间。
    mode="mock" 走直投，用来单独看三种页面的样式。
    """
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        dev = dev or Device()
        r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        dev.log = r.log
        r.preserve_frequency = True
        flight_source = (flight_source or "query").strip().lower()
        if flight_source not in ("query", "manual"):
            raise UiError("航班信息来源只能是自动查询（query）或手动填写（manual）")
        if flight_source == "manual" and not (flight_no or "").strip():
            raise UiError("手动填写航班信息时必须填航班号（例如 MU5137）；"
                          "只有「自动查询真实航班」才能留空由候选池挑选")
        require_root(dev)
        require_device_network(dev, r, test_cloud=False)
        ensure_fans_pipeline(dev, r)
        ensure_prod_cloud(dev, r)
        day = device_date(dev)
        if travel_date and dt.date.fromisoformat(travel_date) != day:
            raise UiError("不自动换日，请使用手机当前测试日期")
        page = transfer_apps.ensure_real(dev, r, trigger_app, drop_other)
        manual = _manual(from_city=from_city, from_code=from_code, from_terminal=from_terminal,
                         to_city=to_city, to_code=to_code, to_terminal=to_terminal,
                         checkin_table=checkin_table, depart_hour=depart_hour,
                         depart_minute=depart_minute, arrive_hour=arrive_hour,
                         arrive_minute=arrive_minute)
        return _run_real(dev, r, page=page, wait_sec=wait_sec, flight_no=flight_no,
                         flight_source=flight_source, manual=manual, sms_writer=sms_writer,
                         dep_city=dep_city, arr_city=arr_city)
    if mode != "mock":
        raise UiError("未知的接驳触发方式：只能是 real / sms / mock")

    def prepare(dev_, r_) -> str:
        page = transfer_apps.resolve(dev_, r_, trigger_app, drop_other)
        out["trigger_app"] = trigger_app or "auto"
        out["page_used"] = page
        return page

    out: dict = {}
    got = common.run_generic(
        dev, emit, intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS, keywords=CARD_KEYWORDS,
        tag="transfer", title=CARD_TITLE, wait_sec=wait_sec,
        prepare=prepare,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    got.update(out)
    return got


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="接驳建议卡片（mock 直投）")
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
