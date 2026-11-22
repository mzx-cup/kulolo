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

为什么只能用直投
----------------
``com.transsion.atomicbrain`` 的 ``assets/rule/`` 一共 81 个 json，**没有任何一个
是这张卡的规则**（对照：易安检 10099、接驳 10100 都有）。也就是说它没有
本地规则入口，真实链路只能靠 ``RemoteRuleLoader`` 的云端 ``regular`` 配置下发
``scene_patterns`` —— 那条路在测试机上从没成功过（``loadConfig: regular empty``）。

所以本场景只走 mock 直投。素材也是这么采的：

    ci.inject(dev, None, 'transsion.intent.aitips.AITIPS_Baggage_Carousel',
              {'tvFlightNo':'MU9191','tvBaggageNo':'12',
               'tvBaggageLabel':'行李转盘','tvFromCode':'SHA','tvToCode':'PEK',
               'tvDepartsTime':'15:00','tvArrivesTime':'17:25'}, tag='bag')

采图与识别
----------
卡片本体 ``(639,238)-(1125,724)``（486x486）。真机实测中文第 1 屏就露、
英文第 7 屏、阿语第 7 屏。
"""

from __future__ import annotations

import scenario_aviation_common as common
from phone_ctl import Device, UiError  # noqa: F401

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


def run(dev: Device | None = None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """直投一张行李转盘卡并等它露出来。"""
    return common.run_generic(
        dev, emit, intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS, keywords=CARD_KEYWORDS,
        tag="baggage", title=CARD_TITLE, wait_sec=wait_sec,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="行李转盘卡片（mock 直投）")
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
