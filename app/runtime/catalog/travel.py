"""出行与快递：航班主卡/附属卡、接驳和快递注册数据。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    ALIPAY_APP_PARAM,
    DROP_OTHER_PARAM,
    TRIGGER_APP_PARAM,
)
import app.scenarios.scenario_airport_security as scenario_airport_security
import app.scenarios.scenario_baggage_carousel as scenario_baggage_carousel
import app.scenarios.scenario_courier as scenario_courier
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_transfer_ride as scenario_transfer_ride


SCENARIOS = [
    {
        "id": "courier_parcel",
        "title": "快递服务卡片",
        "tag": "courier · parcel · sms",
        "desc": "让桌面智慧建议出现「快递提醒 / 取件码」卡片，三条路可选。"
                "默认 auto：先按用户口径四步走（系统时间调到 17:16 → 往短信收件箱"
                "写一条取件码短信 → 时间调到 17:58 → 息屏两分钟 → 亮屏上滑解锁），"
                "解锁后盯 10 秒；没出卡就自动走主路兜底 —— 把一条 MockIntentEvent "
                "直投给宿主的 MOCK 入口（老固件是 atomicbrain 的 DebugService，"
                "新固件自动改走 DemoHost 的 RuleMockService，缺包会自己装），"
                "TACS 按 serviceId=03074 从 APK 预置目录加载 TPK 渲染成卡，"
                "绕开短信、感知器与规则引擎。"
                "选 mock 则跳过发短信与息屏，改完时间直接投卡（几秒出卡，调试用）。"
                "不用 root、不装任何 App；卡片文案跟着系统语言走（中 / 英 / 阿）。",
        "module": scenario_courier,
        "group": "出行&快递服务",
        "icon": "parcel",
        "retryable": False,
        "card_keywords": scenario_courier.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "auto",
             "options": [{"v": "auto", "t": "自动（先短信，出不来直投）"},
                         {"v": "mock", "t": "直投卡片（快，调试用）"},
                         {"v": "sms", "t": "只走短信（还原四步流程）"}]},
            {"key": "hour", "type": "time", "label": "发短信时间", "h": 17, "m": 16},
            {"key": "gap_min", "type": "number", "label": "发完等（分钟）",
             "value": 42, "min": 1, "max": 180, "unit": "分钟"},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 120, "min": 10, "max": 300, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
            {"key": "day_offset", "type": "number", "label": "目标日期往后挪",
             "value": 0, "min": 0, "max": 30, "unit": "天"},
        ],
        "hidden": {"sender": scenario_courier.DEFAULT_SENDER,
                   "body": scenario_courier.DEFAULT_BODY,
                   "code": "3375"},
        "specs": [
            {"k": "发短信", "v": "17:16"},
            {"k": "息屏", "v": "17:58 起 2 分钟"},
            {"k": "主路", "v": "MockIntentEvent 直投 TACS"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "flight_reminder",
        "title": "航班值机提醒",
        "tag": "flight · boarding · sms",
        "desc": "查询当前环境的真实航班，写短信并按起飞窗口触发值机提醒，保留原频控。",
        "module": scenario_flight,
        "group": "出行&快递服务",
        "icon": "plane",
        "retryable": False,
        "card_keywords": scenario_flight.CARD_KEYWORDS,
        "params": [
            {"key": "flight_source", "type": "select", "label": "航班信息", "value": "query",
             "options": [{"v": "query", "t": "自动查询真实航班"}, {"v": "manual", "t": "手动填写测试行程"}]},
            {"key": "flight_no", "type": "text", "label": "航班号（留空自动搜索）", "value": ""},
            {"key": "dep_city", "type": "text", "label": "出发城市（自动查询按此搜真实航班）", "value": ""},
            {"key": "arr_city", "type": "text", "label": "到达城市", "value": ""},
            {"key": "mode", "type": "select", "label": "触发方式", "value": "sms",
             "options": [{"v": "sms", "t": "真实短信（推荐，不回退直投）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "lead_hours", "type": "select", "label": "提醒节点", "value": "6",
             "options": [{"v": "6", "t": "起飞前6小时"}, {"v": "24", "t": "起飞前24小时（起飞日期留空自动取次日）"}]},
            {"key": "sms_writer", "type": "select", "label": "短信写入", "value": "auto",
             "options": [{"v": "auto", "t": "优先 sms-mock skill"},
                         {"v": "skill", "t": "只用 sms-mock skill"},
                         {"v": "builtin", "t": "SmsMock 内置同源写入"}]},
            {"key": "travel_date", "type": "text", "label": "起飞日期（留空：6小时取手机当天，24小时自动取次日）", "value": ""},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 70, "min": 10, "max": 300, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 120, "min": 60, "max": 180, "unit": "秒"},
            {"key": "depart_hour", "type": "number", "label": "起飞时",
             "value": 18, "min": 0, "max": 23, "unit": "点"},
            {"key": "depart_minute", "type": "number", "label": "起飞分（手填）", "value": 15, "min": 0, "max": 59},
            {"key": "arrive_hour", "type": "number", "label": "到达时（手填）", "value": 20, "min": 0, "max": 23},
            {"key": "arrive_minute", "type": "number", "label": "到达分（手填）", "value": 30, "min": 0, "max": 59},
            {"key": "from_city", "type": "text", "label": "出发机场（手填）", "value": "上海虹桥"},
            {"key": "from_code", "type": "text", "label": "出发三字码（手填）", "value": "SHA"},
            {"key": "from_terminal", "type": "text", "label": "出发航站楼（手填）", "value": "T2"},
            {"key": "to_city", "type": "text", "label": "到达机场（手填）", "value": "北京大兴"},
            {"key": "to_code", "type": "text", "label": "到达三字码（手填）", "value": "PKX"},
            {"key": "to_terminal", "type": "text", "label": "到达航站楼（手填）", "value": ""},
            {"key": "checkin_table", "type": "text", "label": "值机柜台（手填）", "value": "C03-D07"},
        ],
        "hidden": {"sender": scenario_flight.DEFAULT_SENDER},
        "specs": [
            {"k": "短信", "v": "起飞前 24h / 6h 前 1 分钟"},
            {"k": "息屏", "v": "跨过那个整点后解锁"},
            {"k": "频控", "v": "保留原状态，无直投兜底"},
            {"k": "限制", "v": "真实链路需 root（自动开国内感知管线）"},
        ],
    },
    {
        "id": "airport_security",
        "title": "航班易安检预约",
        "tag": "airport_security · express security · flight",
        "desc": "让桌面智慧建议出现「易安检预约 / 查询到待出行航班，预约易安检，"
                "过检更快速 / 立即预约」那张卡。默认走真实链路：写入航班短信、"
                "等手机自己把卡推出来（需装支付宝）；调试时可切换 mock 直投，把一条 MockIntentEvent "
                "投给宿主的 MOCK 入口（atomicbrain 的 DebugService，新固件自动改走"
                " DemoHost 的 RuleMockService），TACS 按 serviceId=01468 从 APK "
                "预置目录加载 TPK 渲染成卡。"
                "航班号留空时按「出发城市 → 到达城市」从离线班次表自动搜当天真实航班，"
                "已取消的班次自动顺延下一班，不再钉死某一趟；也可以切成"
                "「手动填写测试行程」自己指定航班号、航线、起降时刻和航站楼。"
                "这张卡的真实规则 rule_id=10099 里带一条 "
                "`app installed check ability`（values=[com.eg.android.AlipayGphone]），"
                "所以真实链路**必须装了支付宝**才出——这就是「下了支付宝才出易安检」的"
                "代码级出处；直投路径不经过规则引擎，没装支付宝也能出。"
                "卡片上 onClickCard 与 onClickReserve 是同一个 alipays:// deeplink，"
                "没装支付宝时点整张卡和点「立即预约」都不会有任何反应（和接驳卡"
                "「公交地铁」同机制）。反编译里 AppInstallCheckAbility 只有 "
                "PMUtils.isAppInstalled，**没有任何下载/安装调用**——系统不会因为"
                "需要它就去装，这一步得人手来。这里可以用「支付宝」参数代替手动装/卸。"
                "采图时中文第 6 屏、英文第 3 屏、阿语第 7 屏露出。",
        "module": scenario_airport_security,
        "group": "出行&快递服务",
        "icon": "shield",
        "retryable": False,
        "card_keywords": scenario_airport_security.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（需支付宝）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "flight_source", "type": "select", "label": "航班信息", "value": "query",
             "options": [{"v": "query", "t": "自动查询真实航班（跳过已取消班次）"},
                         {"v": "manual", "t": "手动填写测试行程"}]},
            {"key": "flight_no", "type": "text", "label": "航班号（自动可留空 / 手填必填）", "value": ""},
            {"key": "dep_city", "type": "text", "label": "出发城市（自动查询按此搜真实航班）", "value": ""},
            {"key": "arr_city", "type": "text", "label": "到达城市", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
            {"key": "depart_hour", "type": "number", "label": "起飞时（手填）",
             "value": 18, "min": 0, "max": 23, "unit": "点"},
            {"key": "depart_minute", "type": "number", "label": "起飞分（手填）", "value": 15, "min": 0, "max": 59},
            {"key": "arrive_hour", "type": "number", "label": "到达时（手填）", "value": 20, "min": 0, "max": 23},
            {"key": "arrive_minute", "type": "number", "label": "到达分（手填）", "value": 30, "min": 0, "max": 59},
            {"key": "from_city", "type": "text", "label": "出发机场（手填）", "value": "上海虹桥"},
            {"key": "from_code", "type": "text", "label": "出发三字码（手填）", "value": "SHA"},
            {"key": "from_terminal", "type": "text", "label": "出发航站楼（手填）", "value": "T2"},
            {"key": "to_city", "type": "text", "label": "到达机场（手填）", "value": "北京大兴"},
            {"key": "to_code", "type": "text", "label": "到达三字码（手填）", "value": "PKX"},
            {"key": "to_terminal", "type": "text", "label": "到达航站楼（手填）", "value": ""},
            {"key": "checkin_table", "type": "text", "label": "值机柜台（手填）", "value": "C03-D07"},
            ALIPAY_APP_PARAM,
        ],
        "specs": [
            {"k": "规则", "v": "10099 · 需装支付宝（真链路）"},
            {"k": "主路", "v": "真实短信链路（默认）/ Mock 直投 01468"},
            {"k": "航线", "from": "dep_city", "v": "自动查询"},
            {"k": "App", "from": "trigger_app"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "baggage_carousel",
        "title": "航班行李转盘",
        "tag": "baggage · carousel · flight",
        "desc": "自动查询已公布抵达状态和转盘号的航班，写入行程短信并等待原生卡片。"
                "设备已在测试环境时，可用手填行程调试。保留设备频控。",
        "module": scenario_baggage_carousel,
        "group": "出行&快递服务",
        "icon": "suitcase",
        "retryable": False,
        "card_keywords": scenario_baggage_carousel.CARD_KEYWORDS,
        "params": [
            {"key": "flight_source", "type": "select", "label": "航班信息", "value": "query",
             "options": [{"v": "query", "t": "自动查询真实航班（跳过已取消/无转盘号班次）"},
                         {"v": "manual", "t": "手动填写测试行程"}]},
            {"key": "flight_no", "type": "text", "label": "航班号（自动可留空 / 手填必填）", "value": ""},
            {"key": "dep_city", "type": "text", "label": "出发城市（自动按城市搜）", "value": ""},
            {"key": "arr_city", "type": "text", "label": "到达城市", "value": ""},
            {"key": "travel_date", "type": "text", "label": "起飞日期（留空手机当天）", "value": ""},
            {"key": "sms_writer", "type": "select", "label": "短信写入", "value": "auto",
             "options": [{"v": "auto", "t": "优先 sms-mock skill"}, {"v": "skill", "t": "只用 sms-mock skill"},
                         {"v": "builtin", "t": "SmsMock 同源写入"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 120, "min": 60, "max": 180, "unit": "秒"},
            {"key": "depart_hour", "type": "number", "label": "起飞时（手填）",
             "value": 15, "min": 0, "max": 23, "unit": "点"},
            {"key": "depart_minute", "type": "number", "label": "起飞分（手填）", "value": 0, "min": 0, "max": 59},
            {"key": "arrive_hour", "type": "number", "label": "到达时（手填）", "value": 17, "min": 0, "max": 23},
            {"key": "arrive_minute", "type": "number", "label": "到达分（手填）", "value": 25, "min": 0, "max": 59},
            {"key": "from_city", "type": "text", "label": "出发机场（手填）", "value": "上海虹桥"},
            {"key": "from_code", "type": "text", "label": "出发三字码（手填）", "value": "SHA"},
            {"key": "from_terminal", "type": "text", "label": "出发航站楼（手填）", "value": "T2"},
            {"key": "to_city", "type": "text", "label": "到达机场（手填）", "value": "北京大兴"},
            {"key": "to_code", "type": "text", "label": "到达三字码（手填）", "value": "PKX"},
            {"key": "to_terminal", "type": "text", "label": "到达航站楼（手填）", "value": ""},
            {"key": "checkin_table", "type": "text", "label": "值机柜台（手填）", "value": "C03-D07"},
            {"key": "baggage_no", "type": "text", "label": "转盘号（手填行程必填）", "value": ""},
        ],
        "specs": [
            {"k": "触发", "v": "短信感知 + 到达后"},
            {"k": "数据", "v": "已到达 + 非空转盘号"},
            {"k": "频控", "v": "保留原状态"},
        ],
    },
    {
        "id": "transfer_ride",
        "title": "航班抵达接驳",
        "tag": "transfer · shuttle · flight",
        "desc": "自动查询已抵达的航班，写入行程短信，由原生规则触发接驳建议。"
                "卡片会根据手机已安装的滴滴和支付宝显示接驳入口。保留设备频控。",
        "module": scenario_transfer_ride,
        "group": "出行&快递服务",
        "icon": "transit",
        "retryable": False,
        "card_keywords": scenario_transfer_ride.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "flight_source", "type": "select", "label": "航班信息", "value": "query",
             "options": [{"v": "query", "t": "自动查询真实航班（跳过已取消班次）"},
                         {"v": "manual", "t": "手动填写测试行程"}]},
            {"key": "flight_no", "type": "text", "label": "航班号（自动可留空 / 手填必填）", "value": ""},
            {"key": "dep_city", "type": "text", "label": "出发城市（自动按城市搜）", "value": ""},
            {"key": "arr_city", "type": "text", "label": "到达城市", "value": ""},
            {"key": "travel_date", "type": "text", "label": "起飞日期（留空手机当天）", "value": ""},
            {"key": "sms_writer", "type": "select", "label": "短信写入", "value": "auto",
             "options": [{"v": "auto", "t": "优先 sms-mock skill"},
                         {"v": "skill", "t": "只用 sms-mock skill"},
                         {"v": "builtin", "t": "SmsMock 内置同源写入"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 120, "min": 60, "max": 180, "unit": "秒"},
            {"key": "depart_hour", "type": "number", "label": "起飞时（手填）",
             "value": 18, "min": 0, "max": 23, "unit": "点"},
            {"key": "depart_minute", "type": "number", "label": "起飞分（手填）", "value": 15, "min": 0, "max": 59},
            {"key": "arrive_hour", "type": "number", "label": "到达时（手填）", "value": 20, "min": 0, "max": 23},
            {"key": "arrive_minute", "type": "number", "label": "到达分（手填）", "value": 30, "min": 0, "max": 59},
            {"key": "from_city", "type": "text", "label": "出发机场（手填）", "value": "上海虹桥"},
            {"key": "from_code", "type": "text", "label": "出发三字码（手填）", "value": "SHA"},
            {"key": "from_terminal", "type": "text", "label": "出发航站楼（手填）", "value": "T2"},
            {"key": "to_city", "type": "text", "label": "到达机场（手填）", "value": "北京大兴"},
            {"key": "to_code", "type": "text", "label": "到达三字码（手填）", "value": "PKX"},
            {"key": "to_terminal", "type": "text", "label": "到达航站楼（手填）", "value": ""},
            {"key": "checkin_table", "type": "text", "label": "值机柜台（手填）", "value": "C03-D07"},
            TRIGGER_APP_PARAM,
            DROP_OTHER_PARAM,
        ],
        "specs": [
            {"k": "规则", "v": "10100 · 航班抵达后才发"},
            {"k": "主路", "v": "短信感知 + 航班抵达状态"},
            {"k": "选页", "v": "index / index_taxi_only / index_transit_only"},
            {"k": "App", "from": "trigger_app"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
]
