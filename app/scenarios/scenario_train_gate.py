r"""火车出行卡片（含「检票口变更」黄色小方块）。

不是新卡，也不用新 intentId
---------------------------
用户看到的「检票口 B15 旁边有个橙黄色小方块写着变更」，是 **同一个 TPK
的另一套 page**，不是另一张卡：

    com.transsion.atomicbrain.aitips.trainreminder_China.tpk   (serviceId 49171)
      pages/index.json                     只有 车次 / 出发时间 / 出发站
      pages/index_ticket_gate.json         底部一块半透明面板：B15 + 检票口，无标签
      pages/index_ticket_gate_change.json  同上面板，但 B15 右边挂橙黄「变更」

``index_ticket_gate_change.json`` 与 ``index_ticket_gate.json`` 逐字节几乎一样，
唯一差别在 ``data`` 块（源码见 ``D:\代码\.dsh-tmp\apkprobe\tpks\train_cn\``）::

    index_ticket_gate_change.json         index_ticket_gate.json
    "delay_bg_color":   "#33FF5F0F"       "delay_bg_color":   "#00000000"
    "delay_text_color": "#FF5F0F"         "delay_text_color": "#00000000"
    "delay_22_image":   "@tpk/assets/.../change.png"   ""
    "delayVisibility":  "visible"         "delayVisibility":  "gone"

页面里那个方块控件是 ``tvGateChangeChip``（id 故意写成 ``tvStatus``），
``text=@data/tvChangeLabel``、``background=@data/delay_22_image``、
``layout_constraintStart_toEndOf=@id/tvGateNo`` —— 正好落在检票口号右边。

怎么切页
--------
载荷**顶层**的 ``cardData.pageId`` 写页面名即可（不是 ``businessData.data``
里）。出处是 brain 的字节码，``TrainChinaCardPublisher.sendGateTrainIntent``
里就是这段：::

    [147] if-0x38 -> 152
    [149] const-string "index_ticket_gate_change.json"   # 有变更
    [151] goto -> 177
    [152] const-string "index_ticket_gate.json"          # 没变更
    [154] invoke TrainChinaCardPublisher.getCardData

``getCardData(pageId)`` 内部 ``JSONObject.put("pageId", pageId)``，宿主再按
这个名字去 TPK 里取 ``pages/<pageId>``。实现见
:func:`card_inject.build_payload` 的 ``page_id`` 参数。

真实短信与接口链路（需国内火车管线）
----------------------------------
``mode=real`` 的变更卡由 scenario_train_gate_api 自动查询车次、写短信、修改
测试服务端检票口，再调时等待。非 FANS ROM 的四条路径被属性门控：
``updateTrainInfo:skip not fans rom.``、``refreshTrainStatus:skip not fans rom.``、
``saveTrainData:not fans rom,but 12306 train.``、
``transferRide:skip later fans trip trainNo=``。这些设备只能使用 mock 调试模式。

渲染字段（``index_ticket_gate_change.json`` 的 ``@data/*``）
----------------------------------------------------------
``tvTrainNo``     车次        D7923
``tvDepartsTime`` 出发时间    09:30
``tvFromCode``    出发站      重庆西
``tvGateNo``      检票口号    B15
``tvGateLabel``   检票口文案  检票口
``tvChangeLabel`` 黄方块文案  变更
``delayVisibility`` / ``delay_bg_color`` / ``delay_text_color`` / ``delay_22_image``
                  黄方块的显隐与配色

卡片本体（1208x2644 真机 dump）落在 ``(639,238)-(1125,724)``，486x486。
"""
from __future__ import annotations

import app.cards.card_inject as card_inject
import app.scenarios.scenario_aviation_common as common
from app.scenarios.scenario_birthday import _cli_emit
from app.devices.phone_ctl import UiError

INTENT_ID = "transsion.intent.aitips.AITIPS_Train_Reminder_China"
SERVICE_ID = "49171"

# 页面：正常 / 变更（见模块 docstring）
PAGE_NORMAL = card_inject.PAGE_TRAIN_GATE
PAGE_CHANGE = card_inject.PAGE_TRAIN_GATE_CHANGE

CARD_TITLE = "火车检票口变更卡片"

# 黄方块的样式（三种语言通用，取自 index_ticket_gate_change.json）
_CHIP = {
    "delayVisibility": "visible",
    "delay_bg_color": "#33FF5F0F",
    "delay_text_color": "#FF5F0F",
    "delay_22_image": "@tpk/assets/images/change.png",
}
# 正常形态要把这几项显式关掉，否则会吃到上一张卡的残留
_CHIP_OFF = {
    "delayVisibility": "gone",
    "delay_bg_color": "#00000000",
    "delay_text_color": "#00000000",
    "delay_22_image": "",
}

# 键名照抄 TPK 49171 的 `pages/index_ticket_gate_change.json` 里的 `@data/*`。
# 阿语（RTL）实测排版正常，不需要缩短文案。
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTrainNo": "D7923",
        "tvDepartsTime": "09:30",
        "tvFromCode": "重庆西",
        "tvGateNo": "B15",
        "tvGateLabel": "检票口",
        "tvChangeLabel": "变更",
        **_CHIP,
    },
    "en": {
        "tvTrainNo": "D7923",
        "tvDepartsTime": "09:30",
        "tvFromCode": "Chongqing West",
        "tvGateNo": "B15",
        "tvGateLabel": "Ticket gate",
        "tvChangeLabel": "Change",
        **_CHIP,
    },
    "ar": {
        "tvTrainNo": "D7923",
        "tvDepartsTime": "09:30",
        "tvFromCode": "تشونغتشينغ الغربية",
        "tvGateNo": "B15",
        "tvGateLabel": "بوابة التذكرة",
        "tvChangeLabel": "تغيير",
        **_CHIP,
    },
}

# 正常形态（无黄方块）的三语文案 —— 留着做对照，主场景不用
CARD_TEXTS_NORMAL: dict[str, dict[str, str]] = {
    lang: {**texts, **_CHIP_OFF} for lang, texts in CARD_TEXTS.items()
}

# 识别关键词：中/英/阿。「变更」在中文卡上最稳，英文用 Change，
# 阿语用 تغيير。车次 D7923 三种语言都一样，放最后兜底。
# 不要用「检票口」单独判 —— 正常形态也有这三个字，区分不出变更。
CARD_KEYWORDS = (
    "变更", "Change", "تغيير",
    "D7923",
)

# 正常形态（无「变更」黄方块）的关键词。卡面上除了车次 D7923 还有
# 「检票口 / Ticket gate」「重庆西 / تشونغتشينغ الغربية」。
# ⚠ 阿语串只在 **mock 直投**时出现在卡面（我们自己填 CARD_TEXTS["ar"]）；
# 真实链路（mode=real，走 scenario_train_gate_api）阿语系统会回退成英文
# 「Ticket gate」——TPK 49171 的 i18n 没有 ar 文件（2026-12-14 真机实测）。
# 所以真实链路命中靠的是 D7923 / 检票口 / Ticket gate 这三串，不是阿语串。
CARD_KEYWORDS_NORMAL = (
    "D7923", "检票口", "Ticket gate",
    "بوابة التذكرة", "تشونغتشينغ الغربية",
)


def card_texts(lang: str, change: bool = True) -> dict[str, str]:
    """取该语言的渲染字段；``change=False`` 时切到无黄方块的正常形态。"""
    table = CARD_TEXTS if change else CARD_TEXTS_NORMAL
    return dict(table.get(lang, table["en"]))


def run(dev=None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        mode: str = "mock",
        change: bool = True,
        train_no: str | None = None, train_station: str | None = None,
        travel_date: str = "", new_gate: str = "",
        dep_city: str = "", arr_city: str = "",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    """按真实短信或直投触发火车检票口卡。

    ``mode=real`` 走 12306 短信入库与火车规则；``mode=mock`` 走 pageId 直投。
    变更卡场景通过测试接口临时覆盖检票口，手机收到更新后由原生规则切页。
    """
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        if change:
            import app.scenarios.scenario_train_gate_api as scenario_train_gate_api
            return scenario_train_gate_api.run(
                dev=dev, emit=emit, train_no=train_no or "", train_station=train_station or "",
                travel_date=travel_date, new_gate=new_gate, wait_sec=wait_sec,
                dep_city=dep_city, arr_city=arr_city,
                control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        import app.scenarios.scenario_train_card as scenario_train_card
        result = scenario_train_card.run(
            dev=dev, emit=emit, kind="gate", mode="real",
            train_no=train_no or "",
            train_station=train_station or "", travel_date=travel_date,
            dep_city=dep_city, arr_city=arr_city,
            wait_sec=wait_sec, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        result["mode"] = "real"
        return result
    if mode != "mock":
        raise UiError("未知的检票口触发方式：只能是 real / sms / mock")
    return common.run_generic(
        dev, emit,
        intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=CARD_TEXTS if change else CARD_TEXTS_NORMAL,
        keywords=CARD_KEYWORDS if change else CARD_KEYWORDS_NORMAL,
        tag="train_gate_change" if change else "train_gate",
        title=CARD_TITLE if change else "火车检票口卡片",
        wait_sec=wait_sec,
        page_id=PAGE_CHANGE if change else PAGE_NORMAL,
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn,
    )


if __name__ == "__main__":
    import argparse
    import sys

    from app.devices.phone_ctl import UiError

    ap = argparse.ArgumentParser(description="火车出行卡片（检票口变更 / 正常）")
    ap.add_argument("--wait-sec", type=int, default=common.MOCK_WATCH_SEC)
    ap.add_argument("--normal", action="store_true",
                    help="出正常检票口卡（无黄色「变更」方块）")
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填")
    ns = ap.parse_args()

    dev = None
    if ns.serial:
        from app.devices.phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    try:
        out = run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec,
                  mode="mock",
                  change=not ns.normal)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
