"""智能路况与异常天气注册数据。"""
from __future__ import annotations

import app.scenarios.scenario_abnormal_weather as scenario_abnormal_weather
import app.scenarios.scenario_smart_traffic as scenario_smart_traffic


SCENARIOS = [
    {
        "id": "smart_traffic",
        "title": "智能路况卡片",
        "tag": "smart · traffic · weather",
        "desc": "优先复用已装的 AtomicBrain，仅在不兼容时换包。天气记忆模式同步天气名称，"
                "模拟服务模式的卡面可能保留原预报。调至上午，通过真实闹钟触发。",
        "module": scenario_smart_traffic,
        "no_cache_clear": True,
        "group": "路况天气",
        "icon": "road",
        "card_keywords": (
            "智能路况", "大雨可能影响车费", "暴雨可能影响", "路况",
            "smart traffic", "traffic conditions", "heavy rain may affect",
            "حركة المرور", "الطرق", "الأمطار",
        ),
        "retryable": False,
        "params": [
            {"key": "abnormal_type", "type": "select", "label": "异常天气",
             "value": 7, "options": [
                 {"v": 7, "t": "暴雨（7）"},
                 {"v": 10, "t": "大雨（10）"},
                 {"v": 12, "t": "中雨（12）"},
                 {"v": 15, "t": "雷雨（15）"},
             ]},
            {"key": "hour", "type": "number", "label": "真实链路系统时间（时）",
             "value": 11, "min": 0, "max": 11},
            {"key": "minute", "type": "number", "label": "真实链路系统时间（分）",
             "value": 28, "min": 0, "max": 59},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
            {"key": "alarm_wait", "type": "number", "label": "等闹钟响",
             "value": 150, "min": 10, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "10058 · 每天 1 次，满额自动顺延至可用日"},
            {"k": "触发", "v": "真实链路（天气记忆 + 末闹 dismiss + 评规则）"},
            {"k": "异常天气", "v": "7 暴雨 / 10 大雨 / 12 中雨 / 15 雷雨"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "abnormal_weather",
        "title": "异常天气卡片",
        "tag": "weather · abnormal · local-mock",
        "desc": "使用测试天气 App（版本 .035，已把接口指向本机反代）的定位城市 72 小时预报。"
                "所选天气由本机反代写入预报的前两个小时，再刷新天气、通知规则引擎并识别桌面卡片。"
                "需先运行 python tools/local_weather_mock.py --port 8899 --tls 并 adb reverse tcp:8899 tcp:8899。",
        "module": scenario_abnormal_weather,
        "group": "路况天气",
        "icon": "road",
        "card_keywords": ("未来 1 小时内预计有",),
        "params": [
            {"key": "weather_code", "type": "select", "label": "异常天气",
             "value": 17, "options": [
                 {"v": code, "t": f"{name}（{code}）"}
                 for code, name in scenario_abnormal_weather.WEATHER_TYPES.items()
             ]},
            {"key": "longitude", "type": "text", "label": "Mock 经度", "value": "106.673"},
            {"key": "latitude", "type": "text", "label": "Mock 纬度", "value": "29.677"},
            {"key": "wait_sec", "type": "number", "label": "等卡片", "value": 60,
             "min": 5, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "10008 · 异常天气"},
            {"k": "天气", "v": "18 种天气代码 × 白天/夜空两套皮肤"},
            {"k": "前置", "v": "测试天气 App（.035 补丁版）· 本机反代 8899"},
            {"k": "素材", "v": "36 张真机卡片 · web-src/public/cards/abnormal_weather_<code>_{day,night}_zh.png"},
        ],
    },
]
