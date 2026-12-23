r"""通用版火车出行卡片的六种 UI 形态（同一张卡 · 六个 TPK 页面）。

为什么是一张卡的六个页面
------------------------
`com.transsion.atomicbrain.aitips.trainreminder.tpk`（serviceId **36092**，
intent `transsion.intent.aitips.AITIPS_Train_Reminder`）里打包了 9 个页面，
宿主按载荷顶层 `cardData.pageId` 去取 `pages/<pageId>` —— 和国内版
`trainreminder_China.tpk`（49171）切「检票口变更」是同一套机制
（见 :mod:`scenario_train_gate` 的 docstring）。六个页面在桌面上的样子：

    index.json              竖排四段：车次 / 出发站 / 火车圆图标 / 到达站 / 发车时间
    index_2info.json        与 index 逐节点相同，**唯一差别**是发车时间那行的
                            textColor 由 card_subtitle_color 变 card_title_color
                            （灰字 → 黑字），实机上几乎看不出，但仍是一页
    index_3word.json        三站名同行（出发站 图标 到达站），下方大片留白，
                            再一行灰字「发车」+ 时间
    index_depart_time.json  发车时间紧贴出发站下方，再是图标 + 到达站
    index_seat.json         座位号「06车车11C」大字 + 灰字「座位号」，
                            底部白圆角面板里放发车时间与站名
    index_ticket_gate.json  检票口「B15」大字 + 灰字「检票口」，底部面板同上

另有 `index_depart_time_nodest` / `index_seat_nodest` /
`index_ticket_gate_nodest` 三页是「没有到达站」的变体（控件名换成
`trainIconHead`、出发站写「重庆西出发」）。它们不在本模块的六个
场景里 —— 那三页是给「目的地未知」的 12306 短信（改签未定 / 中途站
未知）用的，实机上极难稳定复现，收进来会变成「跑了不一定出」的场景。

真实链路
--------
这六个形态在真实链路里的分工（`classes16.dex` 的 `TrainUtils.checkTrain`）：

    depart-6h   sendNormalTrainIntent      → index.json
    depart-4h   sendGateTrainIntent        → index_ticket_gate.json
    depart-3h   sendIndiaTrainIntent       → index.json（非 FANS 线）
    depart-15m  sendSeatTrainIntent        → index_seat.json（seat 为空直接 return）

`index_3word` / `index_2info` / `index_depart_time` 这三个页名在 dex 里
**没有**字符串命中 —— 它们是配置驱动 / 运行时按数据形态选的，不是硬编码。
所以本模块一律走直投，不做短信链路（那条路还额外被 FANS 门槛挡着，见
`scenario_train_card.py`）。

渲染字段（六个页的 `@data/*` 并集）
------------------------------------
`tvTrainNo`      车次            G9401
`tvFromCode`     出发站          重庆北
`tvToCode`       到达站          成都东
`tvDepartsTime`  发车时间        06:40 PM, 15 Jun
`tvDepartsLabel` 发车（仅 3word 页有这一键，不传就吃 TPK 的英文默认值 Departs）
`tvSeatNoPrefix` / `tvSeatNoUnit` / `tvSeatNoSuffix` / `tvSeatLabel`
                   座位号 06 / 车 / 11C / 座位号（仅 seat 页）
`tvGateNo` / `tvGateLabel`
                   检票口 B15 / 检票口（仅 ticket_gate 页）

卡片本体（1208x2644 真机 dump）落在 `(639,241)-(1125,727)`，486x486。
"""
from __future__ import annotations

import app.cards.card_inject as card_inject
import app.scenarios.scenario_aviation_common as common
from app.scenarios.scenario_birthday import _cli_emit

INTENT_ID = card_inject.INTENT_TRAIN
SERVICE_ID = card_inject.SERVICE_ID[INTENT_ID]      # "36092"

# 六个变体：id 后缀（进 hidden.variant）→ 页面名 / 场景标题 / 识别关键词
VARIANTS: dict[str, dict] = {
    "index": {
        "page_id": card_inject.PAGE_TRAIN_V_INDEX,
        "title": "火车卡片（竖排四段）",
        "keywords": ("G9401", "成都东", "Chengdu"),
    },
    "2info": {
        "page_id": card_inject.PAGE_TRAIN_V_2INFO,
        "title": "火车卡片（发车时间黑字）",
        "keywords": ("G9401", "成都东", "Chengdu"),
    },
    "3word": {
        "page_id": card_inject.PAGE_TRAIN_V_3WORD,
        "title": "火车卡片（三站名同行）",
        "keywords": ("G9401", "发车", "Departs"),
    },
    "depart_time": {
        "page_id": card_inject.PAGE_TRAIN_V_DEPART_TIME,
        "title": "火车卡片（时间里贴着出发站）",
        "keywords": ("G9401", "成都东", "Chengdu"),
    },
    "seat": {
        "page_id": card_inject.PAGE_TRAIN_V_SEAT,
        "title": "火车卡片（座位号）",
        "keywords": ("G9401", "座位号", "Seat"),
    },
    "gate": {
        "page_id": card_inject.PAGE_TRAIN_V_GATE,
        "title": "火车卡片（检票口）",
        "keywords": ("G9401", "检票口", "gate"),
    },
}

# 六个页共用的四个字段（真机实测文案，与 TPK 默认值不同）
_BASE: dict[str, dict[str, str]] = {
    "zh": {"tvTrainNo": "G9401", "tvFromCode": "重庆北",
           "tvToCode": "成都东", "tvDepartsTime": "06:40 PM, 15 Jun"},
    "en": {"tvTrainNo": "G9401", "tvFromCode": "Chongqing North",
           "tvToCode": "Chengdu East", "tvDepartsTime": "06:40 PM, 15 Jun"},
    "ar": {"tvTrainNo": "G9401", "tvFromCode": "تشونغتشينغ الشمالية",
           "tvToCode": "تشنغدو الشرقية", "tvDepartsTime": "06:40 PM, 15 Jun"},
}

# 每个变体在共用字段之上追加的键（键名照抄对应 page 的 @data/*）
_EXTRA: dict[str, dict[str, dict[str, str]]] = {
    "index": {},
    "2info": {},
    "3word": {
        "zh": {"tvDepartsLabel": "发车"},
        "en": {"tvDepartsLabel": "Departs"},
        "ar": {"tvDepartsLabel": "المغادرة"},
    },
    "depart_time": {},
    "seat": {
        "zh": {"tvSeatNoPrefix": "06", "tvSeatNoUnit": "车",
               "tvSeatNoSuffix": "11C", "tvSeatLabel": "座位号"},
        "en": {"tvSeatNoPrefix": "06", "tvSeatNoUnit": "Car",
               "tvSeatNoSuffix": "11C", "tvSeatLabel": "Seat"},
        "ar": {"tvSeatNoPrefix": "06", "tvSeatNoUnit": "عربة",
               "tvSeatNoSuffix": "11C", "tvSeatLabel": "المقعد"},
    },
    "gate": {
        "zh": {"tvGateNo": "B15", "tvGateLabel": "检票口"},
        "en": {"tvGateNo": "B15", "tvGateLabel": "Ticket gate"},
        "ar": {"tvGateNo": "B15", "tvGateLabel": "بوابة التذكرة"},
    },
}


def card_texts(lang: str, variant: str = "index") -> dict[str, str]:
    """取该语言 + 该变体的渲染字段（缺省语言回落 en）。"""
    base = _BASE.get(lang, _BASE["en"])
    extra = _EXTRA.get(variant, {}).get(lang, _EXTRA.get(variant, {}).get("en", {}))
    return {**base, **extra}


# 阿拉伯语识别关键词。选「阿拉伯语」触发时卡面整张都是阿语，
# VARIANTS 里那三个中/英关键词一个都命中不了（card_probe.match_any 是纯子串
# 匹配，不做语言归一），卡明明出来了也会被判成没出卡 → 白跑重试。
# 文案取自 _BASE["ar"] 与 _EXTRA[variant]["ar"]，与卡面逐字一致。
_AR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "index": ("تشونغتشينغ الشمالية", "تشنغدو الشرقية"),
    "2info": ("تشونغتشينغ الشمالية", "تشنغدو الشرقية"),
    "depart_time": ("تشونغتشينغ الشمالية", "تشنغدو الشرقية"),
    "3word": ("المغادرة", "تشونغتشينغ الشمالية"),
    "seat": ("المقعد", "عربة"),
    "gate": ("بوابة التذكرة",),
}


def variant_keywords(variant: str = "index") -> tuple[str, ...]:
    key = variant if variant in VARIANTS else "index"
    base_kw = tuple(VARIANTS[key]["keywords"])
    return base_kw + _AR_KEYWORDS.get(key, ())


def run(dev=None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        variant: str = "index",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    """直投通用版火车卡片的指定 UI 形态。

    `variant` 取 :data:`VARIANTS` 的键。没有 `mode=sms` —— 真实链路被
    FANS 门槛挡着，且三个页名在 dex 里没有硬编码，只有直投能稳定复现这六种版式。
    """
    key = variant if variant in VARIANTS else "index"
    spec = VARIANTS[key]
    table = {lang: card_texts(lang, key) for lang in ("zh", "en", "ar")}
    out = common.run_generic(
        dev, emit,
        intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=table,
        keywords=tuple(spec["keywords"]),
        tag=f"train_var_{key}",
        title=spec["title"],
        wait_sec=wait_sec,
        page_id=spec["page_id"],
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn,
    )
    out["variant"] = key
    out["page_id"] = spec["page_id"]
    return out


if __name__ == "__main__":
    import argparse
    import sys

    from app.devices.phone_ctl import UiError

    ap = argparse.ArgumentParser(
        description="通用版火车卡片的六个 UI 形态（TPK 36092 切页）")
    ap.add_argument("--variant", default="index",
                    choices=sorted(VARIANTS), help="要出哪一种形态")
    ap.add_argument("--wait-sec", type=int, default=common.MOCK_WATCH_SEC)
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填")
    ns = ap.parse_args()

    dev = None
    if ns.serial:
        from app.devices.phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    try:
        out = run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec,
                  variant=ns.variant)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
