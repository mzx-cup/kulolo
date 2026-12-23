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

import app.cards.card_probe as card_probe
import app.scenarios.scenario_aviation_common as common
import app.scenarios.scenario_flight as scenario_flight
import app.devices.transfer_apps as transfer_apps
from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import Runner, device_date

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
        dep_city: str = "", arr_city: str = "", flight_no: str = "",
        flight_source: str = "query",
        depart_hour: int = scenario_flight.DEFAULT_DEPART_HOUR,
        depart_minute: int = scenario_flight.DEFAULT_DEPART_MINUTE,
        arrive_hour: int = scenario_flight.DEFAULT_ARRIVE_HOUR,
        arrive_minute: int = scenario_flight.DEFAULT_ARRIVE_MINUTE,
        from_city: str = scenario_flight.DEFAULT_FROM_CITY,
        from_code: str = "SHA",
        from_terminal: str = scenario_flight.DEFAULT_FROM_TERMINAL,
        to_city: str = scenario_flight.DEFAULT_TO_CITY,
        to_code: str = "PKX",
        to_terminal: str = scenario_flight.DEFAULT_TO_TERMINAL,
        checkin_table: str = "C03-D07",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """真实链路按「始发城市 → 终点城市」自动搜真实航班，再写短信等易安检卡。

    trigger_app 决定要不要动设备上的支付宝（这张卡只跟支付宝有关）：
      ""       不动设备 —— 直投照样出卡（素材就是这么采的）
      "alipay" 确保支付宝装着（共享盘 XAPK 自动装）→ 点「立即预约」真能跳
      "none"   卸掉支付宝 —— 用户看到的现场：真实链路出不了卡、点也没反应
    drop_other="0" 时只装不卸（这张卡只有支付宝一个 App，实际只在 "none" 有意义）。

    dep_city / arr_city 留空时先查上海出发，再扩到全国候选；填了就按指定范围查询。
    flight_source="manual" 时改用手填的 flight_no + 航线/时刻/航站楼，
    接口查不到那趟也能出计划（和航班值机提醒同一套手填语义）。
    """
    out: dict = {}
    mode = (mode or "mock").strip().lower()
    if mode in ("real", "sms"):
        dev = dev or Device()
        r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
        dev.log = r.log
        transfer_apps.resolve_alipay(dev, r, trigger_app or "alipay", drop_other)
        from app.domain.trip_environment import ensure_fans_pipeline, ensure_prod_cloud, require_device_network
        ensure_fans_pipeline(dev, r)
        ensure_prod_cloud(dev, r)
        require_device_network(dev, r, test_cloud=False)
        from app.scenarios.scenario_flight_api import prepared_data
        day = device_date(dev)
        flight_source = (flight_source or "query").strip().lower()
        if flight_source not in ("query", "manual"):
            raise UiError("航班信息来源只能是自动查询（query）或手动填写（manual）")
        if flight_source == "manual" and not (flight_no or "").strip():
            raise UiError("手动填写航班信息时必须填航班号（例如 MU5137）；"
                          "只有「自动查询真实航班」才能留空由候选池挑选")
        manual = dict(from_city=from_city,
                      from_terminal=from_terminal,
                      to_city=to_city,
                      to_terminal=to_terminal,
                      from_code=from_code, to_code=to_code,
                      depart_hour=depart_hour,
                      depart_minute=depart_minute,
                      arrive_hour=arrive_hour,
                      arrive_minute=arrive_minute,
                      checkin_table=checkin_table)
        # prepared_data 负责：按城市对取候选 → 逐班查 /api/flight/detail →
        # 跳过已取消的班次 → 把选中的那班推进测试服务端，退场时恢复原数据。
        # 手填模式只用用户给的航班号，接口查不到也照样按手填字段造计划。
        with prepared_data(dev, r, day=day, number=flight_no, source=flight_source,
                           lead_hours=6, manual=manual, window_day=day,
                           phase="checkin", dep_city=dep_city, arr_city=arr_city) as plan:
            depart = plan["depart"]
            row = plan["row"]
            number = plan["query"]["flightNo"]
            r.log(f"真实航班 {number}：{row.get('FlightDepAirport') or row.get('FlightDep')}"
                  f" → {row.get('FlightArrAirport') or row.get('FlightArr')} {depart:%H:%M}")
            # 盯卡必须用**易安检自己的**关键词：这张卡面既没有航班号、
            # 也没有「值机」字样，以前借用等航班值机卡的那套判据，会在
            # card_probe 里一路刷「当前屏不是目标卡：易安检预约 / …」，
            # 硬等满整个观察窗口后才由下面的 wait_card 再找一遍。
            real = scenario_flight._run_real(
                dev, r, lang=scenario_flight.card_inject.device_lang(dev),
                target_day=depart.date(), depart_hour=depart.hour,
                depart_minute=depart.minute, lead_hours=6,
                flight_no=number,
                from_city=row.get("FlightDepAirport") or row.get("FlightDep") or "",
                from_terminal=row.get("FlightHTerminal") or "",
                to_city=row.get("FlightArrAirport") or row.get("FlightArr") or "",
                to_terminal=row.get("FlightTerminal") or "",
                sender=scenario_flight.DEFAULT_SENDER, body=None,
                off_sec=scenario_flight.OFF_SECONDS, wait_sec=wait_sec,
                probe_keywords=CARD_KEYWORDS, probe_words=(),
                probe_tag=CARD_TITLE, probe_step="等易安检预约卡露出来（保留频控）")
            hit = real.get("card_hit")
            if hit is None:
                # 短信链路已经跑完（含息屏跨点），再给桌面一点时间把卡渲染出来。
                found, kw, box = scenario_flight.card_inject.wait_card(
                    dev, r, INTENT_ID, CARD_KEYWORDS,
                    wait_sec=max(6, int(wait_sec)), shot_tag=CARD_TITLE)
                if not found or box is None:
                    raise UiError("真实航班短信已写入，但易安检卡未在智慧建议中出现；请确认支付宝已安装")
                hit = card_probe.CardHit(where="home", text=found, keyword=kw or "",
                                         texts=[t for t in (found or "").split(" / ") if t],
                                         box=box)
                r.shot(CARD_TITLE)
            else:
                # _run_real 命中时已经截过一张（probe_tag=CARD_TITLE），不重复截。
                found, kw, box = hit.text, hit.keyword, hit.box
            r.pre_hit = hit
            # 必须在场景里就地确认入库：main.py 的收尾只认 confirm_state，
            # 不在这里 confirm 的话，出了卡也只会落一句「场景跑完但没确认」。
            if not r.confirm():
                raise UiError("易安检预约卡入库确认失败")
        if flight_source == "manual":
            source_text = f"手填行程 {from_city} → {to_city}"
        else:
            source_text = f"按 {plan['dep_city'] or row.get('FlightDep', '')} → {plan['arr_city'] or row.get('FlightArr', '')} 自动搜到真实航班"
        return {"mode": "real", "path": "sms", "card_texts": (found,),
                "flight_no": number, "flight_source": flight_source,
                "card_keyword": kw or "", "card_box": box, "ok": True,
                "summary": f"完成。{source_text} {number}（{depart:%H:%M}），"
                           f"已通过真实航班短信触发易安检预约卡。"}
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
        from app.devices.phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    from app.scenarios.scenario_birthday import _cli_emit
    try:
        print("\n完成：", run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
