"""节日祝福卡片注册数据。"""
from __future__ import annotations

import app.scenarios.scenario_festival as scenario_festival


SCENARIOS = [
    {
        "id": "festival_xinnian",
        "title": "新年",
        "tag": "festival · New Year",
        "desc": "把系统日期调到新年当天（2027-01-01，云端 HOLIDAY 卡表里新年在 2027 年）、"
                "时间调到 13:00 之后，回桌面常亮等待 1 分钟，锁屏后上滑解锁，"
                "检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("新年", "元旦", "新年快乐", "元旦快乐", "New Year", "Happy New Year"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "xinnian"},
        "specs": [
            {"k": "日期", "v": "2027-01-01"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_duanwu",
        "title": "端午节",
        "tag": "festival · Dragon Boat",
        "desc": "把系统日期调到端午节当天（2026-06-19）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("端午", "龙舟", "端午安康", "Dragon Boat"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "duanwu"},
        "specs": [
            {"k": "日期", "v": "2026-06-19"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_zhongqiu",
        "title": "中秋节",
        "tag": "festival · Mid-Autumn",
        "desc": "把系统日期调到中秋节当天（2026-09-25）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("中秋", "月饼", "团圆", "月圆", "Mid-Autumn", "Moon Festival"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "zhongqiu"},
        "specs": [
            {"k": "日期", "v": "2026-09-25"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_guoqing",
        "title": "国庆节",
        "tag": "festival · National Day",
        "desc": "把系统日期调到国庆节当天（2026-10-01）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("国庆", "National Day"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "guoqing"},
        "specs": [
            {"k": "日期", "v": "2026-10-01"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_dongzhi",
        "title": "冬至",
        "tag": "festival · Winter Solstice",
        "desc": "把系统日期调到冬至当天（2026-12-21）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("冬至", "Winter Solstice"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "dongzhi"},
        "specs": [
            {"k": "日期", "v": "2026-12-21"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_shengdanye",
        "title": "圣诞夜",
        "tag": "festival · Christmas Eve",
        "desc": "把系统日期调到圣诞夜当天（2026-12-24）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("圣诞", "平安夜", "Christmas", "Christmas Eve"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "shengdanye"},
        "specs": [
            {"k": "日期", "v": "2026-12-24"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_shengdan",
        "title": "圣诞节",
        "tag": "festival · Christmas",
        "desc": "把系统日期调到圣诞节当天（2026-12-25）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("圣诞", "Christmas"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "shengdan"},
        "specs": [
            {"k": "日期", "v": "2026-12-25"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
    {
        "id": "festival_chunjie",
        "title": "春节",
        "tag": "festival · Spring Festival",
        "desc": "把系统日期调到春节当天（2027-02-06，明年）、时间调到 13:00 之后"
                "，回桌面常亮等待 1 分钟，锁屏后重新亮屏并上滑解锁，检查桌面「智慧建议」部件上的节日祝福卡片。",
        "module": scenario_festival,
        "card_keywords": ("春节", "春节快乐", "Spring Festival", "Chinese New Year"),
        "params": [
            {"key": "hour", "type": "time", "label": "系统时间", "h": 13, "m": 0},
            {"key": "wait_sec", "type": "number", "label": "常亮等待",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "hidden": {"festival": "chunjie"},
        "specs": [
            {"k": "日期", "v": "2027-02-06（明年）"},
            {"k": "等待", "from": "wait_sec", "suffix": "s"},
        ],
    },
]
