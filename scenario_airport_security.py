r"""易安检预约卡片（airport_security · 出行&快递服务组）。

卡片是谁发出的
--------------
TPK ``01468``（``com.transsion.atomicbrain.aitips.easysecurity``），
intentId ``transsion.intent.aitips.AITIPS_Airport_Security``。
渲染字段（TPK ``pages/index.json`` 的 ``@data/*``）：

    tvTitle / tvTerminal / tvSubtitle / btnReserve

真机文案（``i18n/zh-CN.json``）：
    标题「易安检预约」、副标题「查询到待出行航班，预约易安检，过检更快速」、
    按钮「立即预约」；英文 ``Easy Security Check`` / ``Book Now``。

为什么「装了支付宝才出」
------------------------
``assets/rule/AITIPS_Airport_Security.json`` 是这张卡的预置规则：

    "rule_id": "10099", "active_abilities": [61], "abilities": [13, 61],
    "logic_type": "AND", "conflict_policy": "DROP",
    "rule_constraints": [
      {"ability": 61, "description": "airport security empty ability",
       "logic": "EQUAL", "value_type": "Int",    "values": ["0"]},
      {"ability": 13, "description": "app installed check ability",
       "logic": "EQUAL", "value_type": "String", "values": ["com.eg.android.AlipayGphone"]}
    ]

ability 13 就是 ``AppInstallCheckAbility`` —— 真机日志里没装支付宝时打的是

    TAB.AppInstallCheckAbility: isAbilityMatch:values=[com.eg.android.AlipayGphone] not match.
    TAB.RuleManager: isRuleMatch AND not match:sb=13, ruleId=10099

**直投路径不经过规则引擎**，所以本机没装支付宝也能出卡（本页的素材就是这么采的）。

点「立即预约」为什么也不跳
--------------------------
``pages/index.json`` 里 ``onClickCard`` 与 ``onClickReserve`` 是**同一个** action：

    {"type": "activity", "action": "android.intent.action.VIEW",
     "uri": "alipays://platformapi/startapp?appId=2021001175631285&page=%2FsubPages%2FeSecurity%2FqueryForm&..."}

纯 deeplink，没装支付宝时点整张卡和点按钮都毫无反应 —— 和接驳卡的
``onClickTransit``（``alipays://platformapi/startapp?appId=200011235``）同一机制。
所以「装没装支付宝」决定的是：真实链路出不出卡 + 点下去跳不跳得过去，
而**系统不会因为需要它就去下载**（反编译里没有任何安装调用）。

装/卸开关见 ``transfer_apps.resolve_alipay``，参数是 ``trigger_app`` /
``drop_other``（与接驳卡同名同语义，只是选项里没有滴滴）。

和 fans 门槛的关系
------------------
``AirportSecurityIntent``（classes4.dex）的 8 个方法里**没有** ``IS_FANS_ROM``
引用（只有 ``rule/engine/flight/FlightManager`` 有），所以这张卡不受
``persist.sys.fans.support`` 限制。

采图与识别
----------
卡片本体在 1208x2644 屏上占 ``(639,238)-(1125,724)``（486x486）。真机实测
中文第 6 屏、英文第 3 屏、阿语第 7 屏露出（轮播位置每次不同，靠竖滑找）。
"""

from __future__ import annotations

import datetime as dt

import scenario_aviation_common as common
import scenario_flight
import transfer_apps
from phone_ctl import Device, UiError
from scenario_birthday import Runner, device_date

INTENT_ID = "transsion.intent.aitips.AITIPS_Airport_Security"
SERVICE_ID = "01468"

# 三语文案，键名照抄 TPK 的 @data/*
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "易安检预约",
        "tvTerminal": "T2",
        "tvSubtitle": "查询到待出行航班，预约易安检，过检更快速",
        "btnReserve": "立即预约",
    },
    "en": {
        "tvTitle": "Easy Check",
        "tvTerminal": "T2",
        "tvSubtitle": "Book fast screening for your flight",
        "btnReserve": "Book Now",
    },
    "ar": {
        "tvTitle": "فحص الأمن",
        "tvTerminal": "T2",
        "tvSubtitle": "احجز فحص الأمن السهل",
        "btnReserve": "احجز الآن",
    },
}

# 桌面识别关键词（中/英/阿）。main.py 的场景注册表直接引用。
# 英文标题取 `Easy Check` 而不是 `Easy Security Check` —— 真机实测标题宽度
# 只够 10 个字符左右，`Easy Security Check` 会被截成 `Easy Securit…`。
CARD_KEYWORDS = (
    "易安检预约", "易安检", "预约易安检",
    "Easy Check", "Book Now",
    "فحص الأمن", "احجز الآن",
)

CARD_TITLE = "易安检预约卡片"


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。"""
    return dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))


def run(dev: Device | None = None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        mode: str = "mock",
        trigger_app: str = "", drop_other: str = "1",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """直投一张易安检预约卡并等它露出来。

    trigger_app 决定要不要动设备上的支付宝（这张卡只跟支付宝有关）：
      ""       不动设备 —— 直投照样出卡（素材就是这么采的）
      "alipay" 确保支付宝装着（共享盘 XAPK 自动装）→ 点「立即预约」真能跳
      "none"   卸掉支付宝 —— 用户看到的现场：真实链路出不了卡、点也没反应
    drop_other="0" 时只装不卸（这张卡只有支付宝一个 App，实际只在 "none" 有意义）。
    """
    out: dict = {}
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        dev = dev or Device()
        r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        dev.log = r.log
        transfer_apps.resolve_alipay(dev, r, trigger_app or "alipay", drop_other)
        # 01468 在部分固件的 atomiccore Room 注册表里缺失；真实规则已经命中
        # 时会出现「filter by service not found」，先重建一次 assets 注册表。
        common.reset_tpk_registry(dev, r)
        depart = dt.datetime.combine(device_date(dev), dt.time(
            scenario_flight.DEFAULT_DEPART_HOUR, scenario_flight.DEFAULT_DEPART_MINUTE))
        scenario_flight._run_real(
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
        found, kw, box = scenario_flight.card_inject.wait_card(
            dev, r, INTENT_ID, CARD_KEYWORDS, wait_sec=max(6, int(wait_sec)), shot_tag=CARD_TITLE)
        if not found or box is None:
            raise UiError("真实航班短信已写入，但易安检卡未在智慧建议中出现；请确认支付宝已安装")
        return {"mode": "real", "path": "sms", "card_texts": (found,),
                "card_keyword": kw or "", "card_box": box, "ok": True,
                "summary": "完成。已通过真实航班短信触发易安检预约卡。"}
    if mode != "mock":
        raise UiError("未知的易安检触发方式：只能是 real / sms / mock")

    def prepare(dev_, r_) -> None:
        # 这张卡没有变体页，钩子只负责装/卸支付宝；返回 None = 用默认首页。
        transfer_apps.resolve_alipay(dev_, r_, trigger_app, drop_other)
        out["trigger_app"] = trigger_app or "auto"
        return None

    got = common.run_generic(
        dev, emit, intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS, keywords=CARD_KEYWORDS,
        tag="security", title=CARD_TITLE, wait_sec=wait_sec,
        prepare=prepare,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    got.update(out)
    return got


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="易安检预约卡片（mock 直投）")
    ap.add_argument("--wait-sec", type=int, default=common.MOCK_WATCH_SEC)
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填 —— Device() 默认按字母序取第一台，"
                         "很可能挑到没装 full 包的那台，直投会报 no service started")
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
