"""重要日卡片注册数据（生日、纪念日、考试、节日提醒等）。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    important_day_keywords,
)
import app.scenarios.scenario_birthday as scenario_birthday
import app.scenarios.scenario_greeting as scenario_greeting


SCENARIOS = [
    {
        "id": "birthday",
        "title": "生日策划案卡片",
        "tag": "birthday · card",
        "desc": "建生日事件，把系统时间调到生日前 3 天，息屏 60 秒后亮屏上滑解锁，"
                "验证锁屏上的策划案卡片。",
        "module": scenario_birthday,
        "params": [
            {"key": "offset_days", "type": "number", "label": "生日 = 今天 +",
             "value": 4, "min": 1, "max": 27, "unit": "天"},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 9, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "card_keywords": important_day_keywords("plan"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "from": "offset_days", "prefix": "今天 + ", "suffix": " 天"},
        ],
    },
    {
        "id": "greeting",
        "title": "生日祝福卡片",
        "tag": "greeting · card",
        "desc": "把手机时间调到日历里设置的生日当天，息屏静候约 1 分钟，"
                "再亮屏上滑解锁，查看锁屏上的祝福卡片。"
                "日历里没有生日时会自动在「今天+1」新建一个。",
        "module": scenario_greeting,
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 9, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "card_keywords": important_day_keywords("greeting"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "v": "生日当天"},
        ],
    },
    {
        "id": "anniversary",
        "title": "纪念日策划案卡片",
        "tag": "anniversary · card",
        "desc": "建纪念日事件（重要日里选「纪念日」），把系统时间调到纪念日前 3 天，"
                "息屏 60 秒后第一次解锁，回桌面再等 1 分钟，二次息屏亮屏后"
                "验证锁屏上的纪念日提醒卡片。",
        "module": scenario_birthday,
        # 注意：这里**不写** unsupported_note。纪念日策划案卡在 NOTE 系列上
        # 确实不出卡，但同一份代码换到非 NOTE 机型应该能正常跑，所以改由
        # 前端按 /api/status 的 modelInfo.is_note 实时置灰（见 actions/oobe.ts）。
        # 写死 unsupported_note 会把所有机型都拦掉。
        "params": [
            {"key": "offset_days", "type": "number", "label": "纪念日 = 今天 +",
             "value": 4, "min": 1, "max": 27, "unit": "天"},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "anniversary", "ev_display": "纪念日",
                  "desktop_wait_sec": 90},
        "card_keywords": important_day_keywords("plan"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "from": "offset_days", "prefix": "今天 + ", "suffix": " 天"},
        ],
    },
    {
        "id": "anniversary_greeting",
        "title": "纪念日动效卡片",
        "tag": "anniversary · effect",
        "desc": "把手机时间调到日历里设置的纪念日当天，息屏 60 秒后第一次解锁，"
                "回桌面再等 1 分钟，二次息屏亮屏后查看锁屏上的纪念日动效卡片。"
                "日历里没有纪念日时会自动在「今天+1」新建一个。",
        "module": scenario_greeting,
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "anniversary", "ev_display": "纪念日",
                   "desktop_wait_sec": 90},
        "card_keywords": important_day_keywords("greeting"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "v": "纪念日当天"},
        ],
    },
    {
        "id": "exam",
        "title": "考试考前提醒卡片",
        "tag": "exam · card",
        "desc": "建考试事件（重要日里选「Exam Day」），把系统时间调到考试前 3 天，"
                "息屏 60 秒后亮屏上滑解锁，验证锁屏上的考前提醒卡片。",
        "module": scenario_birthday,
        "params": [
            {"key": "offset_days", "type": "number", "label": "考试 = 今天 +",
             "value": 4, "min": 1, "max": 27, "unit": "天"},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 9, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "exam", "ev_display": "考试"},
        "card_keywords": important_day_keywords("plan"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "from": "offset_days", "prefix": "今天 + ", "suffix": " 天"},
        ],
    },
    {
        "id": "exam_greeting",
        "title": "考试祝福卡片",
        "tag": "exam · blessing",
        "desc": "把手机时间调到日历里设置的考试当天，息屏静候约 1 分钟，再亮屏"
                "上滑解锁，查看锁屏上的考试祝福卡片。日历里没有考试事件时会自动"
                "在「今天+1」新建一个。",
        "module": scenario_greeting,
        "icon": "exam",
        "card_keywords": important_day_keywords("greeting"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 9, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "exam", "ev_display": "考试"},
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "v": "考试当天"},
        ],
    },
    {
        "id": "show_day",
        "title": "追星提醒卡片",
        "tag": "show day · concert",
        "desc": "把手机时间调到日历里设置的观演日（Show Day）当天，息屏静候约 1 分钟"
                "再亮屏上滑解锁，然后补一次「马上息屏、马上亮屏、上滑解锁」，"
                "查看锁屏上的追星提醒卡片。日历里没有该事件时会自动在「今天+1」新建。",
        "module": scenario_greeting,
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "performance", "ev_display": "观演日",
                   "second_off_sec": 2},
        "card_keywords": important_day_keywords("reminder"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "v": "观演日当天"},
        ],
    },
    {
        "id": "important_day",
        "title": "重要日提醒卡片",
        "tag": "important day · reminder",
        "desc": "不用勾选任何类型，直接在日历重要日里输入名字新建事件，把手机时间"
                "调到该事件当天，息屏静候约 1 分钟再亮屏上滑解锁，查看锁屏上的"
                "重要日提醒卡片。",
        "module": scenario_greeting,
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 9, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "息屏",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"ev_value": "none", "ev_display": "重要日", "no_lookup": True},
        "card_keywords": important_day_keywords("reminder"),
        "specs": [
            {"k": "息屏", "from": "wait_sec", "suffix": "s"},
            {"k": "目标", "v": "重要日当天"},
        ],
    },
]
