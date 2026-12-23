"""停电、交通与停水公告注册数据（含 17.1 公告工厂调用）。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    _notice_171_card,
)
import app.scenarios.scenario_power_outage as scenario_power_outage
import app.scenarios.scenario_power_outage_171 as scenario_power_outage_171
import app.scenarios.scenario_power_outage_171_24 as scenario_power_outage_171_24
import app.scenarios.scenario_power_outage_restore_171 as scenario_power_outage_restore_171
import app.scenarios.scenario_power_restore as scenario_power_restore
import app.scenarios.scenario_power_saving as scenario_power_saving
import app.scenarios.scenario_traffic_restore_171 as scenario_traffic_restore_171
import app.scenarios.scenario_traffic_warning_171 as scenario_traffic_warning_171
import app.scenarios.scenario_water_outage_restore_171 as scenario_water_outage_restore_171
import app.scenarios.scenario_water_outage_warning_171 as scenario_water_outage_warning_171


SCENARIOS = [
    {
        "id": "power_outage_warning",
        "title": "停电预警卡片",
        "tag": "kplc · outage · warning",
        "desc": "默认走真实链路（需 root 版设备）：触发日不再写死——先现读 KPLC 官网 #powerschedule 最新一期公告 PDF，"
                "取内罗毕的停电日，触发日 = 停电日 − 1 天（规则 64379 匹配的是「次日」公告），"
                "并用设备侧 kplc_api 复核该日确实有能匹配 Nairobi/KE-30 的公告；官网读不到会直接报错，"
                "不会偷偷退回写死日期。然后把常住区写成 KE-30/Nairobi（直接给 TceService 的 MMKV 写地理编码正缓存 "
                "+ 注入 5 夜证据，绕开这台机器上已失效的 Google 地理编码），清 atomiccore + atomicbrain，"
                "时间调到目标日 11:49，息屏 60 秒后亮屏解锁，由规则 64379 自己去拉 KPLC 公告出卡。"
                "真实链路失败会直接报错，不再静默改走直投——出不了卡就要看到底卡在哪一步。"
                "调试时可显式选「直投」，那只是验证卡片渲染，不代表规则链路跑通。",
        "module": scenario_power_outage,
        "group": "停电建议",
        "icon": "bolt",
        "retryable": False,
        "card_keywords": (
            "停电预警", "请提前做好电力储备", "停电", "电力储备",
            "power outage", "outage", "kplc",
            "انقطاع التيار", "انقطاع الكهرباء", "الكهرباء",
        ),
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [
                 {"v": "real", "t": "真实触发（需 root，默认）"},
                 {"v": "mock", "t": "直投（仅调试渲染，不代表链路通）"},
             ]},
            {"key": "date_source", "type": "select", "label": "日期来源", "value": "site",
             "options": [
                 {"v": "site", "t": "现读 KPLC 官网公告（默认）"},
                 {"v": "manual", "t": "手工指定（下面三项生效）"},
             ]},
            {"key": "year", "type": "number", "label": "触发年份（手工指定时）",
             "value": 2026, "min": 2024, "max": 2100},
            {"key": "month", "type": "number", "label": "触发月份（手工指定时）",
             "value": 12, "min": 1, "max": 12},
            {"key": "day", "type": "number", "label": "触发日（手工指定时）",
             "value": 1, "min": 1, "max": 31},
            {"key": "hour", "type": "number", "label": "触发小时",
             "value": 11, "min": 8, "max": 23},
            {"key": "minute", "type": "number", "label": "触发分钟",
             "value": 49, "min": 0, "max": 59},
            {"key": "off_sec", "type": "number", "label": "息屏等待",
             "value": 60, "min": 10, "max": 300, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "64379 · KPLC"},
            {"k": "主路", "v": "真实链路 64379（KPLC 公告 + 常住区）"},
            {"k": "常住区", "v": "KE-30 / Nairobi（MMKV 正缓存注入）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "power_outage_warning_171",
        "title": "停电预警卡片（72小时）",
        "tag": "Mercalco · 17.1 · 72h",
        "desc": "提前 72 小时的停电预警，卡面有水龙头底图。自动切测试环境，"
                "从 Rizal、San Pablo City、Nagcarlan 依次查公告并在展示窗口内验卡。",
        "module": scenario_power_outage_171,
        "group": "停电建议",
        "icon": "bolt",
        "retryable": False,
        "card_keywords": scenario_power_outage_171.CARD_KEYWORDS,
        "params": [
            {"key": "country", "type": "text", "label": "国家码", "value": "PH"},
            {"key": "county", "type": "text", "label": "County", "value": ""},
            {"key": "city", "type": "text", "label": "City", "value": "Rizal"},
            {"key": "area", "type": "text", "label": "Area", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "每次等待公告", "value": 35,
             "min": 20, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "系统", "v": "17.1"},
            {"k": "测试数据", "v": "PH / Rizal、San Pablo City、Nagcarlan"},
            {"k": "验收", "v": "startTime - showTime = 72 小时；智慧建议实卡"},
            {"k": "运行后", "v": "保留展示时间，可从设备面板恢复自动校时"},
        ],
    },
    {
        "id": "power_outage_warning_171_24",
        "title": "停电预警卡片（24小时）",
        "tag": "Mercalco · 17.1 · 24h",
        "desc": "提前 24 小时的停电预警，使用无水龙头底图的样式。自动切测试环境，"
                "从 Rizal、San Pablo City、Nagcarlan 依次查公告并在展示窗口内验卡。",
        "module": scenario_power_outage_171_24,
        "group": "停电建议",
        "icon": "bolt",
        "retryable": False,
        "card_keywords": scenario_power_outage_171.CARD_KEYWORDS,
        "params": [
            {"key": "country", "type": "text", "label": "国家码", "value": "PH"},
            {"key": "county", "type": "text", "label": "County", "value": ""},
            {"key": "city", "type": "text", "label": "City", "value": "Rizal"},
            {"key": "area", "type": "text", "label": "Area", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "每次等待公告", "value": 35,
             "min": 20, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "系统", "v": "17.1"},
            {"k": "测试数据", "v": "PH / Rizal、San Pablo City、Nagcarlan"},
            {"k": "验收", "v": "startTime - showTime = 24 小时；智慧建议实卡"},
            {"k": "运行后", "v": "保留展示时间，可从设备面板恢复自动校时"},
        ],
    },
    _notice_171_card("power_outage_restore_171", "停电恢复卡片（17.1）",
                     scenario_power_outage_restore_171, "停电建议", "bolt",
                     "PH", "San Pablo City", "PH / Nagcarlan、San Pablo City、Rizal"),
    {
        "id": "power_outage_saving",
        "title": "停电省电提醒卡片",
        "tag": "kplc · outage · saving",
        "desc": "只走真实链路（需 root 版设备），不再有直投兜底。流程：联通网络后把时区改成内罗毕、"
                "国家改成 KE，时间拨到目标日 12:29，清 atomiccore + atomicbrain，然后**断网**"
                "（不断网的话 atomicbrain 启动 50~60 秒后会把 KPLC 公告缓存刷成真实数据，"
                "而真实公告 county 里没有 KE-xx，规则 64380 要求的 STRONG 命中永远不成立），"
                "直接往 atomicbrain 的 MMKV（brain_SP）写一条 county=KE-30 的公告缓存，"
                "再通过 DebugService 的 query 通道把电池注入成「30% 且放电中」"
                "（dumpsys battery 对 atomicbrain 无效），拨到 12:30，息屏 10 秒后亮屏解锁。"
                "注意：当前 X6765（atomicbrain 17.00.00.124）上 64380 的 ruleId 不在 isRuleSkip 的"
                "设置开关表里，会被判为 skip，意图阶段不执行——这是 ROM 的结构性限制，"
                "场景会把这行证据打到日志里。调试用的「直投」留作显式选项，只验证卡片渲染。",
        "module": scenario_power_saving,
        "group": "停电建议",
        "icon": "bolt",
        "retryable": False,
        "card_keywords": (
            "省电建议", "开启省电模式", "省电模式", "建议您及时开启省电",
            "power saving", "battery saver", "save power",
            "توفير الطاقة", "توفير البطارية", "توفير",
        ),
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [
                 {"v": "real", "t": "真实触发（需 root，默认）"},
                 {"v": "mock", "t": "直投（仅调试渲染，不代表链路通）"},
             ]},
            {"key": "year", "type": "number", "label": "触发年份",
             "value": 2026, "min": 2024, "max": 2100},
            {"key": "month", "type": "number", "label": "触发月份",
             "value": 9, "min": 1, "max": 12},
            {"key": "day", "type": "number", "label": "触发日",
             "value": 18, "min": 1, "max": 31},
            {"key": "hour", "type": "number", "label": "触发小时",
             "value": 12, "min": 0, "max": 23},
            {"key": "minute", "type": "number", "label": "触发分钟",
             "value": 30, "min": 0, "max": 59},
            {"key": "battery", "type": "number", "label": "mock 电量",
             "value": 30, "min": 1, "max": 100, "unit": "%"},
            {"key": "off_sec", "type": "number", "label": "息屏等待",
             "value": 10, "min": 10, "max": 300, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "64380 · KPLC 省电"},
            {"k": "主路", "v": "真实链路 64380（TPK 64379 index_v2 渲染）"},
            {"k": "缓存", "v": "KE-30 公告 · 断网写入 MMKV"},
            {"k": "电池", "v": "query 通道注入 · 30% 放电"},
        ],
    },
    {
        "id": "power_outage_restore",
        "title": "停电恢复卡片",
        "tag": "kplc · outage · restoration",
        "desc": "只走真实链路（需 root 版设备），不再有直投兜底。流程同省电卡：时区改内罗毕、"
                "国家 KE，时间先拨到目标日 12:29，清 atomiccore + atomicbrain，**断网**后往 "
                "atomicbrain 的 MMKV（brain_SP）写一条 county=KE-30 的停电公告缓存"
                "（09:00-21:00 EAT），再拨到 16:30（停电开始 2 小时后、结束之前），"
                "息屏 10 秒后亮屏解锁。开跑前会先 dumpsys battery reset 清掉上一轮残留的电池 mock，"
                "否则省电卡会抢走同一个 conflict_group 把恢复卡挤掉。"
                "注意：当前 X6765（atomicbrain 17.00.00.124）上 64381 同样不在 isRuleSkip 的"
                "设置开关表里、且没有独立 TPK（只能借 64379 的 index_v3 页渲染），"
                "场景会把跳过证据打到日志里。",
        "module": scenario_power_restore,
        "group": "停电建议",
        "icon": "bolt",
        "retryable": False,
        "card_keywords": (
            "电力恢复时间", "恢复时间", "电力已恢复", "供电已恢复", "电力恢复",
            "power restoration", "power restored", "restoration time",
            "استعادة الكهرباء", "عودة الكهرباء", "وقت الاستعادة",
        ),
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [
                 {"v": "real", "t": "真实触发（需 root，默认）"},
                 {"v": "mock", "t": "直投（仅调试渲染，不代表链路通）"},
             ]},
            {"key": "year", "type": "number", "label": "触发年份",
             "value": 2026, "min": 2024, "max": 2100},
            {"key": "month", "type": "number", "label": "触发月份",
             "value": 9, "min": 1, "max": 12},
            {"key": "day", "type": "number", "label": "触发日",
             "value": 18, "min": 1, "max": 31},
            {"key": "hour", "type": "number", "label": "触发小时",
             "value": 16, "min": 0, "max": 23},
            {"key": "minute", "type": "number", "label": "触发分钟",
             "value": 30, "min": 0, "max": 59},
            {"key": "off_sec", "type": "number", "label": "息屏等待",
             "value": 10, "min": 10, "max": 300, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "64381 · KPLC 恢复"},
            {"k": "主路", "v": "真实链路 64381（TPK 64379 index_v3 渲染）"},
            {"k": "缓存", "v": "KE-30 公告 · 断网写入 MMKV"},
            {"k": "前置", "v": "dumpsys battery reset 清残留"},
        ],
    },
    _notice_171_card("traffic_warning_171", "交通管制预警卡片（17.1）",
                     scenario_traffic_warning_171, "交通管制", "road",
                     "NG", "Lagos", "NG / Lagos、Ibadan、Abuja、Onitsha、Port Harcourt、Kano、Kaduna、KE / Nairobi"),
    _notice_171_card("traffic_restore_171", "交通恢复卡片（17.1）",
                     scenario_traffic_restore_171, "交通管制", "road",
                     "NG", "Lagos", "NG / Lagos、Ibadan、Abuja、Onitsha、Port Harcourt、Kano、Kaduna、KE / Nairobi"),
    _notice_171_card("water_outage_warning_171", "停水预警卡片（17.1）",
                     scenario_water_outage_warning_171, "停水建议", "wave",
                     "TZ", "Pwani", "TZ / Pwani、Dar es Salaam、Dodoma、Arusha、Mwanza、Mbeya、KE / Eldoret、Nairobi、Mombasa"),
    _notice_171_card("water_outage_restore_171", "停水恢复卡片（17.1）",
                     scenario_water_outage_restore_171, "停水建议", "wave",
                     "TZ", "Pwani", "TZ / Pwani、Dar es Salaam、Dodoma、Arusha、Mwanza、Mbeya、KE / Eldoret、Nairobi、Mombasa"),
]
