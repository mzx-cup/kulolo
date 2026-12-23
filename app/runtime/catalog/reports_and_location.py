"""月报/年报与位置感知卡片注册数据。"""
from __future__ import annotations

import app.scenarios.scenario_cross_region as scenario_cross_region
import app.scenarios.scenario_summary_report as scenario_summary_report


SCENARIOS = [
    {
        "id": "monthly_summary",
        "title": "月度总结卡片",
        "tag": "summary · monthly",
        "desc": "把系统时间调到符合规则的第二个周一 08:59（预留联网满 30 天的余量），"
                "息屏等待 60 秒后解锁识别；没出卡会自动切到下一个合规周一。"
                "最多准备 8 个候选，按总重试预算安全提前收尾。",
        "module": scenario_summary_report,
        "group": "体验报告卡片",
        "icon": "calendar",
        "retryable": False,
        # 总结类卡片靠系统定时 + 云端下发渲染，pm clear launcher3 会把智慧建议
        # 小部件整个删掉，之后每轮只能读到空小部件 —— 所以禁止清缓存重试。
        "no_cache_clear": True,
        "card_keywords": ("月度总结", "本月总结", "体验报告", "monthly summary", "monthly report",
                          "ملخص شهري", "تقرير شهري", "ملخص الشهر"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "解锁后等待",
              "value": 90, "min": 30, "max": 180, "unit": "秒"},
        ],
        "hidden": {"report_type": "monthly"},
        "specs": [
            {"k": "日期", "v": "第二个周一（联网余量≥30 天）"},
            {"k": "时间", "v": "08:59"},
            {"k": "息屏", "v": "60s"},
            {"k": "失败重试", "v": "自动切下一合规周一（候选最多 8 个，受时间预算约束）"},
        ],
    },
    {
        "id": "yearly_summary",
        "title": "年度总结卡片",
        "tag": "summary · yearly",
        "desc": "把系统时间调到下一个 12月25日 08:59，息屏等待 60 秒后解锁识别；"
                "没出卡会自动切到下一年的 12月25日；最多准备 8 个候选，按总重试预算安全提前收尾。",
        "module": scenario_summary_report,
        "group": "体验报告卡片",
        "icon": "star",
        "retryable": False,
        # 同月度卡：pm clear launcher3 会让智慧建议小部件消失，禁止清缓存重试。
        "no_cache_clear": True,
        # 真机实测年度卡文案是 `Hi, your Annual Summary is ready. / 2026`，
        # 注意是 Annual Summary（不是 Annual Report）——旧关键词里只有
        # "yearly summary" / "annual report"，实测把已经出来的卡判成了没出卡。
        "card_keywords": ("年度总结", "年度报告", "体验报告",
                          "annual summary", "yearly summary", "annual report",
                          "annual review",
                          "ملخص سنوي", "تقرير سنوي", "مراجعة سنوية"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "解锁后等待",
              "value": 90, "min": 30, "max": 180, "unit": "秒"},
        ],
        "hidden": {"report_type": "yearly"},
        "specs": [
            {"k": "日期", "v": "12月25日"},
            {"k": "时间", "v": "08:59"},
            {"k": "息屏", "v": "60s"},
            {"k": "失败重试", "v": "自动切下一年的 12月25日（候选最多 8 个，受时间预算约束）"},
        ],
    },
    # ── 位置感知卡片：一张卡一个场景 ─────────────────────────────
    # 以前这里是**一个** cross_region 带 method 下拉，出的是三张不同的卡。
    # 但前端卡片库按「场景 id」查实拍图 / 多语卡面（actions/cards.ts: artFor →
    # cardLangArts(scenarioId)），一个场景只能挂一张卡的图 —— 三张卡挤在一个
    # id 下，另外两张永远显示不出卡面。所以按 festival_* 的做法拆成多个场景，
    # 共用同一个 module，用 hidden 把 method 焊死（hidden 会被 _allowed_params
    # 合并进合法键并填默认值，见 main.py:_allowed_params）。
    # 拆分粒度：
    #   · cross_country_apps / cross_country / cross_country_translate
    #     —— 同一次 mock_country 触发的三张轮播卡（第 1 / 2 / 3 张），
    #        method 全是 mock_country，只是各挂自己那张卡面。
    #   · cross_city_delhi / cross_city_newdelhi —— city_code 1148 / 1057。
    #   · cross_region 只保留真实链路（定位切换），实际可能出上面任意一张，
    #     所以不挂固定卡面。
    {
        "id": "cross_country_apps",
        "title": "跨国卡片 · 应用中心（第 1 张）",
        "tag": "location · cross border · apps",
        "desc": "跨国三张轮播里的第 1 张。Mock 直发 LocationEvent"
                "（country_code=IN，city_code 留空）后，智慧建议槽会依次轮播"
                "应用推荐 / 漫游流量 / 面对面翻译三张卡；这张是 App Center 的"
                "「App Center / Local Apps / Top Recommended」。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        # 阿语卡面上那两行是「التطبيقات…（应用）/ أعلى التوصيات（最推荐）」，
        # 只登记英中三词的话选阿拉伯语触发永远认不出卡。
        "card_keywords": ("App Center", "Local Apps", "Top Recommended",
                          "أعلى التوصيات", "التطبيقات"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "Mock 下发后等待",
             "value": 10, "min": 5, "max": 120, "unit": "秒"},
        ],
        "hidden": {"method": "mock_country"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 空"},
            {"k": "卡组位置", "v": "第 1 张（共 3 张）"},
        ],
    },
    {
        "id": "cross_country",
        "title": "跨国卡片 · 漫游流量（第 2 张）",
        "tag": "location · cross border · roam",
        "desc": "跨国三张轮播里的第 2 张。Mock 直发 LocationEvent"
                "（country_code=IN，city_code 留空），"
                "等几秒回桌面认卡。出 TPK CROSS_BORDER_DATA_TRAFFIC 的"
                "「漫游流量 / 多档流量套餐，自由选择」白卡。只有中 / 阿两语 —— "
                "en-US 下这条 intent 被 TACS 的 intentDefinition 白名单过滤"
                "（213 条里没有它），改日期、改时段、换区域、重启都试过，出不来。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        "card_keywords": ("漫游流量", "多档流量套餐", "بيانات التجوال", "باقات بيانات",
                          "Roaming", "roaming data"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "Mock 下发后等待",
             "value": 10, "min": 5, "max": 120, "unit": "秒"},
        ],
        "hidden": {"method": "mock_country"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 空"},
            {"k": "语言", "v": "中 · 阿（en 出不来）"},
        ],
    },
    {
        "id": "cross_country_translate",
        "title": "跨国卡片 · 面对面翻译（第 3 张）",
        "tag": "location · cross border · translate",
        "desc": "跨国三张轮播里的第 3 张。同一次 Mock LocationEvent 下发后，"
                "智慧建议槽轮播到第 3 屏就是「面对面翻译 / 拍照翻译」"
                "（TPK AITIPS_COUNTRY_TRANSLATE，宿主 com.zaz.translate）。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        # 阿语卡面是「الترجمة وجها لوجه（面对面翻译）/ ترجمة الصور（拍照翻译）」，
        # 不登记就只能在中文/英文卡上认出这张。
        "card_keywords": ("面对面翻译", "拍照翻译", "Face-to-face Translation",
                          "Image Translation",
                          "الترجمة وجها لوجه", "ترجمة الصور"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "Mock 下发后等待",
             "value": 10, "min": 5, "max": 120, "unit": "秒"},
        ],
        "hidden": {"method": "mock_country"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 空"},
            {"k": "卡组位置", "v": "第 3 张（共 3 张）"},
        ],
    },
    {
        "id": "cross_city_delhi",
        "title": "跨城卡片 · 德里",
        "tag": "location · city 1148",
        "desc": "Mock 直发 LocationEvent（country_code=IN，city_code=1148），"
                "出 TPK CITY_INTRO 的「欢迎来到 德里 / Welcome to Delhi / "
                "مرحبًا بكم في دلهي」城市航拍卡，三语都实测出过卡。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        "card_keywords": ("德里", "Delhi", "دلهي", "欢迎来到", "مرحبًا بكم في"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "Mock 下发后等待",
             "value": 10, "min": 5, "max": 120, "unit": "秒"},
        ],
        "hidden": {"method": "mock_city_1148"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 1148"},
            {"k": "语言", "v": "中 · 英 · 阿"},
        ],
    },
    {
        "id": "cross_city_newdelhi",
        "title": "跨城卡片 · 新德里",
        "tag": "location · city 1057",
        "desc": "Mock 直发 LocationEvent（country_code=IN，city_code=1057），"
                "出 TPK CITY_INTRO 的「欢迎来到 新德里 / Welcome to New Delhi / "
                "مرحبًا بكم في نيودلهي」莲花庙底图卡，三语都实测出过卡。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        "card_keywords": ("新德里", "New Delhi", "نيودلهي", "欢迎来到", "مرحبًا بكم في"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "Mock 下发后等待",
             "value": 10, "min": 5, "max": 120, "unit": "秒"},
        ],
        "hidden": {"method": "mock_city_1057"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 1057"},
            {"k": "语言", "v": "中 · 英 · 阿"},
        ],
    },
    {
        "id": "cross_region",
        "title": "跨国 / 跨城卡片 · 定位切换",
        "tag": "location · cross region",
        "desc": "真实链路：把定位改到上海 (31.230416,121.473701) 亮屏停留，"
                "再切到新德里 (28.6139,77.209) 亮屏停留，上滑回桌面出卡。"
                "两种城市都待过，最终出跨国卡还是跨城卡取决于系统最后认到的城市，"
                "所以这张不挂固定卡面。上面的三条 Mock 场景更快，日常验证用那个。",
        "module": scenario_cross_region,
        "group": "位置感知卡片",
        "icon": "globe",
        "retryable": False,
        "card_keywords": ("漫游流量", "بيانات التجوال", "德里", "Delhi", "دلهي",
                          "新德里", "New Delhi", "نيودلهي"),
        "params": [
            {"key": "wait_min", "type": "number", "label": "每地停留",
             "value": 20, "min": 1, "max": 60, "unit": "分钟"},
            {"key": "settle_sec", "type": "number", "label": "回桌面后等待",
             "value": 15, "min": 5, "max": 60, "unit": "秒"},
        ],
        "hidden": {"method": "location"},
        "specs": [
            {"k": "事件", "v": "LocationEvent"},
            {"k": "国家 / 城市码", "v": "IN / 空 · 1148 · 1057"},
            {"k": "语言", "v": "跟随系统"},
        ],
    },
]
