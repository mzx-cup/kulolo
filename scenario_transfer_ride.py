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

只有一个恒满足的空条件 —— 但这条规则**只在航班抵达后才由 FlightManager 发出**，
所以真实链路跟航班卡一样被 ``persist.sys.fans.support`` 挡在门外。
``TransferRideIntent``（classes4.dex）本身不含 ``IS_FANS_ROM`` 引用，
所以直投不受影响。

采图与识别
----------
卡片本体 ``(639,238)-(1125,724)``（486x486）。真机实测中文第 7 屏、
英文第 7 屏、阿语第 6/7 屏。
"""

from __future__ import annotations

import scenario_aviation_common as common
from phone_ctl import Device, UiError  # noqa: F401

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
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """直投一张接驳建议卡并等它露出来。"""
    return common.run_generic(
        dev, emit, intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS, keywords=CARD_KEYWORDS,
        tag="transfer", title=CARD_TITLE, wait_sec=wait_sec,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)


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
