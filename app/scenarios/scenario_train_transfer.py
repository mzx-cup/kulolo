r"""火车待出行接驳建议卡片（train_transfer_ride_mock · 出行&快递服务组）。

这不是一张新卡 —— 它是接驳建议 TPK 40503 的**火车变体**
------------------------------------------------------
「火车将发车」这句文案本来就写在接驳建议 TPK 里：

``com.transsion.atomicbrain.aitips.flightshuttle.tpk`` → ``i18n/zh-CN.json``::

    {"strings": {
      "card_title": "接驳建议",
      "flight_arrived": "航班已抵达",
      "choose_transfer": "可选择适合你的接驳方式",
      "train_arrived": "火车将发车",                  ← 火车版的标题
      "choose_transfer_train": "可选择适合你的抵达方式",  ← 火车版的副标题
      "taxi": "打车",
      "transit": "公交地铁"}}

``i18n/en-US.json`` 对应 ``train_arrived:"The train will depart"``、
``choose_transfer_train:"Choose the arrival method that suits you"``。

所以火车版 = **同一个 TPK 40503 / 同一个 intentId，
只是把 tvTitle 填成「火车将发车」、tvSubtitle 填成「可选择适合你的抵达方式」**。
不需要新 TPK，也不需要新的 intentId。

跟 ``scenario_transfer_ride``（航班抵达版）的关系
------------------------------------------------
两者共用 TPK 40503 的 4 个渲染字段 ``tvTitle / tvSubtitle / tvTaxiLabel /
tvTransitLabel``，只有前两个字段的文案不同。为了不复制那套骨架，
这里直接复用 ``scenario_aviation_common.run_generic``，只换文案表和关键词。

为什么不做真实链路
------------------
火车那条真实链路（``AITIPS_Train_Reminder`` / 36092）在 ``TrainManager`` 里
被 ``persist.sys.fans.support`` 挡死，反编译出来的日志串就有四条：

    updateTrainInfo:skip not fans rom.
    refreshTrainStatus:skip not fans rom.
    saveTrainData:not fans rom,but 12306 train.
    transferRide:skip later fans trip trainNo=

本机 ``persist.sys.fans.support`` 为空、又没有 root 写不了，所以真实短信链路
必然不出卡。**直投不受影响** —— ``TransferRideIntent`` 本身不含
``IS_FANS_ROM`` 引用。

已实测
------
真机 Infinix X6766（``ro.build.version.sdk=37``）第 0 屏就露出卡片，
``card_box=(611,213,1153,801)``，标题「火车将发车」、副标题
「可选择适合你的抵达方式」、两个按钮「打车」「公交地铁」。
"""

from __future__ import annotations

import app.scenarios.scenario_aviation_common as common
import app.devices.transfer_apps as transfer_apps
from app.devices.phone_ctl import Device, UiError  # noqa: F401

# 跟接驳建议卡完全一样 —— 火车版复用的就是这个 TPK
INTENT_ID = "transsion.intent.aitips.AITIPS_Transfer_Ride"
SERVICE_ID = "40503"

# 三语文案，键名照抄 TPK 的 @data/*。取值全部来自 TPK 自己的
# i18n/zh-CN.json 与 i18n/en-US.json，不是我编的。
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "火车将发车",
        "tvSubtitle": "可选择适合你的抵达方式",
        "tvTaxiLabel": "打车",
        "tvTransitLabel": "公交地铁",
    },
    "en": {
        # 标题用 TPK 原文（"The train will depart" 在标题行容得下）；
        # 副标题与按钮标签却必须短 —— TPK 的副标题只有两行、按钮宽度也固定，
        # 直接照抄 i18n 会被省略号吃掉。实测原文
        # "Choose the arrival method that suits you" 渲染成
        # "Choose the arrival method that suits…"、按钮 "Ride-Hailing" 渲染成
        # "Ride-Haili…"，很难看。跟接驳建议卡保持一致的短写法。
        "tvTitle": "The train will depart",
        "tvSubtitle": "Choose how you arrive",
        "tvTaxiLabel": "Taxi",
        "tvTransitLabel": "Transit",
    },
    "ar": {
        "tvTitle": "سيغادر القطار",
        "tvSubtitle": "اختر وسيلة الوصول",
        "tvTaxiLabel": "سيارة أجرة",
        "tvTransitLabel": "النقل العام",
    },
}

# 桌面识别关键词（中/英/阿）。
# 前三档是关键：标题一定在，两个按钮词一定在。副标题太长、且英文副标题
# （"Choose the arrival method that suits you"）超过 TPK 标题行的 10 字容量
# 会被省略号吃掉，不能当判据。
CARD_KEYWORDS = (
    "火车将发车", "打车", "公交地铁",
    "The train will depart", "Taxi", "Transit",
    "سيغادر القطار", "سيارة أجرة", "النقل العام",
)

CARD_TITLE = "火车待出行接驳卡片"


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。"""
    return dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))


def run(dev: Device | None = None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        mode: str = "mock",
        trigger_app: str = "", drop_other: str = "1",
        train_no: str = "", train_station: str = "", travel_date: str = "",
        dep_city: str = "", arr_city: str = "",
        offline_fallback: str = "1",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """直投一张火车版接驳卡并等它露出来。

    trigger_app / drop_other 与 scenario_transfer_ride.run 完全一致：同一个 TPK
    40503，同一套「按滴滴 / 支付宝装没装挑 page」的规则，只是文案换成 train_arrived。
    """
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        import app.scenarios.scenario_train_card as scenario_train_card
        result = scenario_train_card.run(
            dev=dev, emit=emit, kind="transfer", mode="real",
            train_no=train_no, train_station=train_station, travel_date=travel_date,
            dep_city=dep_city, arr_city=arr_city,
            wait_sec=wait_sec, trigger_app=trigger_app, drop_other=drop_other,
            offline_fallback=offline_fallback,
            control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        result["mode"] = "real"
        return result
    if mode != "mock":
        raise UiError("未知的火车接驳触发方式：只能是 real / sms / mock")

    def prepare(dev_, r_) -> str:
        page = transfer_apps.resolve(dev_, r_, trigger_app, drop_other)
        out["trigger_app"] = trigger_app or "auto"
        out["page_used"] = page
        return page

    out: dict = {}
    got = common.run_generic(
        dev, emit, intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS, keywords=CARD_KEYWORDS,
        tag="train_transfer", title=CARD_TITLE, wait_sec=wait_sec,
        prepare=prepare,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    got.update(out)
    return got


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="火车待出行接驳卡片（mock 直投）")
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
