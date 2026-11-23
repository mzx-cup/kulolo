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

import datetime as dt

import scenario_aviation_common as common
import scenario_flight
import transfer_apps
from phone_ctl import Device, UiError
from scenario_birthday import Runner, device_date, set_system_datetime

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
    "接驳建议", "打车", "公交地铁",
    "Shuttle", "Taxi", "Transit",
    "توصية النقل", "سيارة أجرة", "النقل العام",
)

CARD_TITLE = "接驳建议卡片"


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。"""
    return dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))


def run(dev: Device | None = None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        mode: str = "mock",
        trigger_app: str = "", drop_other: str = "1",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """直投一张接驳建议卡并等它露出来。

    trigger_app 决定这次投哪一页、以及要不要动设备上的 App：
      ""       自动 —— 按设备现状复刻真实链路（都不装时照样画两按钮的首页）
      "both"   两个都装 → index.json
      "didi"   只要滴滴 → index_taxi_only.json（底部只剩打车）
      "alipay" 只要支付宝 → index_transit_only.json（底部只剩公交地铁）
      "none"   都不装 → index.json，但点按钮不会有反应（用户看到的现场）
    drop_other="0" 时，只装不改动另一个 App（直投能切页，只是点按钮仍可能跳不过去）。
    """
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        dev = dev or Device()
        r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        dev.log = r.log
        page = transfer_apps.resolve(dev, r, trigger_app, drop_other)
        depart = dt.datetime.combine(device_date(dev), dt.time(
            scenario_flight.DEFAULT_DEPART_HOUR, scenario_flight.DEFAULT_DEPART_MINUTE))
        real = scenario_flight._run_real(
            dev, r, lang=scenario_flight.card_inject.device_lang(dev),
            target_day=depart.date(), depart_hour=depart.hour,
            depart_minute=depart.minute, lead_hours=6,
            flight_no=scenario_flight.DEFAULT_FLIGHT_NO,
            from_city=scenario_flight.DEFAULT_FROM_CITY,
            from_terminal=scenario_flight.DEFAULT_FROM_TERMINAL,
            to_city=scenario_flight.DEFAULT_TO_CITY,
            to_terminal=scenario_flight.DEFAULT_TO_TERMINAL,
            sender=scenario_flight.DEFAULT_SENDER, body=None,
            off_sec=scenario_flight.OFF_SECONDS, wait_sec=wait_sec)
        if not real.get("sms_body"):
            raise UiError("航班短信没有写入，无法继续验证抵达接驳真实链路")
        arrive = depart + dt.timedelta(hours=2, minutes=15)
        r.step(f"把时间调到抵达后 {arrive:%H:%M}，派发 TIME_TICK 驱动抵达规则")
        set_system_datetime(dev, r, arrive.date(), arrive.hour, arrive.minute)
        dev.shell("am broadcast -a android.intent.action.TIME_TICK")
        found, kw, box = scenario_flight.card_inject.wait_card(
            dev, r, INTENT_ID, CARD_KEYWORDS, wait_sec=max(6, int(wait_sec)), shot_tag=CARD_TITLE)
        if not found or box is None:
            raise UiError("真实航班短信已写入，但抵达接驳卡未在智慧建议中出现")
        return {"mode": "real", "path": "sms", "page_used": page,
                "card_texts": (found,), "card_keyword": kw or "", "card_box": box,
                "ok": True, "summary": "完成。已通过真实航班短信与抵达时间触发接驳建议卡。"}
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
        from phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    from scenario_birthday import _cli_emit
    try:
        print("\n完成：", run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
