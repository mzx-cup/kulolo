"""时间管理、生活服务与 17.1 智慧建议注册数据。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    LOCALE_PARAM,
    METHOD_OPTIONS,
)
import app.scenarios.scenario_alarm as scenario_alarm
import app.scenarios.scenario_alarm_close as scenario_alarm_close
import app.scenarios.scenario_alarm_prompt as scenario_alarm_prompt
import app.scenarios.scenario_app_suggest as scenario_app_suggest
import app.scenarios.scenario_transsion_work as scenario_transsion_work
import app.scenarios.scenario_suggestion_171 as suggestions


SCENARIOS = [
    {
        "id": "wake_alarm_delay",
        "title": "起床闹钟延迟卡片",
        "tag": "wake alarm · delay",
        "desc": "预热默认 0 即跳过刷机预热（新配方，适用于已正常使用过的设备，"
                "省 10 分钟；实测 3/3 出卡）；改成 10~30 分钟是 QA 原配方（10/10）。"
                "设每天 04:01 的闹钟，把系统时间调到周三 23:33，做一次息屏/亮屏/解锁"
                "转换产生屏幕状态感知记录后保持解锁亮屏活跃到 23:40:30（规则按 "
                "[23:30,23:40) 窗口的 screen/screenLock 感知记录判定，窗口内必须发生过"
                "真实屏幕转换，全程亮屏零转换不会出卡），"
                "看桌面/通知栏是否出现「起床闹钟延迟」卡片。",
        "module": scenario_alarm,
        "group": "时间管理",
        "icon": "clock",
        "retryable": False,
        "card_keywords": ("延后", "睡得有点晚", "闹钟", "alarm", "delay", "snooze",
                          "تأجيل", "منبه", "تأخير", "غفوة"),
        "params": [
            {"key": "method", "type": "select", "label": "触发方式",
             "value": "real", "options": METHOD_OPTIONS},
            {"key": "warmup_min", "type": "number", "label": "刷机预热",
             "value": 0, "min": 0, "max": 30, "unit": "分钟"},
            {"key": "wait_sec", "type": "number", "label": "活跃保持",
             "value": 450, "min": 450, "max": 900, "unit": "秒"},
        ],
        "specs": [
            {"k": "闹钟", "v": "每天 04:01"},
            {"k": "测试", "v": "周三 23:33 转换一次 → 23:40:30 活跃"},
            {"k": "预热", "from": "warmup_min", "suffix": "min"},
        ],
    },
    {
        "id": "alarm_early_prompt",
        "title": "提前打开提示卡片",
        "tag": "alarm · early prompt",
        "desc": "先设每天 04:05 的闹钟再关掉（闹钟仍在列表里、处于关闭状态）；"
                "系统时间调到周日 19:09，息屏等 60 秒、再亮屏等 60 秒，"
                "桌面「智慧建议」应出现「要开启明天的闹钟吗？」卡片。",
        "module": scenario_alarm_prompt,
        "group": "时间管理",
        "icon": "clock",
        "retryable": False,
        "card_keywords": ("要开启明天的闹钟吗", "明天是工作日", "开启明天的闹钟",
                          "turn on tomorrow", "tomorrow's alarm", "workday",
                          "تشغيل منبه الغد", "غدًا يوم عمل", "تفعيل المنبه"),
        "params": [
            {"key": "method", "type": "select", "label": "触发方式",
             "value": "real", "options": METHOD_OPTIONS},
            {"key": "wait_sec", "type": "number", "label": "息屏/亮屏各等待",
             "value": 60, "min": 30, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "闹钟", "v": "每天 04:05（关闭）"},
            {"k": "测试", "v": "周日 19:09 → 19:11"},
        ],
    },
    {
        "id": "alarm_early_close",
        "title": "提前关闭提示卡片",
        "tag": "alarm · early close",
        "desc": "设置每天 04:05 闹钟并保持每日闹钟开启；"
                "系统时间调到周五 19:09，先息屏等待 60 秒，再亮屏等待 60 秒；"
                "之后桌面「智慧建议」应出现「明天是休息日 / 要关闭明天的闹钟吗？」。",
        "module": scenario_alarm_close,
        "group": "时间管理",
        "icon": "clock",
        "retryable": False,
        "card_keywords": ("要关闭明天的闹钟吗", "明天是休息日", "关闭明天的闹钟",
                          "turn off tomorrow", "tomorrow's alarm", "day off",
                          # 实测 ar-EG 卡片原文：خذ استراحة. / إيقاف تشغيل منبّه الغد؟ / إيقاف التشغيل
                          # 注意是「إيقاف تشغيل」（关闭+启用）不是「إيقاف」，
                          # منبّه 带 shadda（ّ），照抄原文才匹配得上。
                          "إيقاف تشغيل منبّه الغد", "إيقاف تشغيل منبه الغد",
                          "غدًا يوم راحة", "غدا يوم راحة", "تعطيل المنبه"),
        "params": [
            {"key": "method", "type": "select", "label": "触发方式",
             "value": "real", "options": METHOD_OPTIONS},
            {"key": "wait_sec", "type": "number", "label": "息屏/亮屏各等待",
             "value": 60, "min": 30, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "闹钟", "v": "每天 04:05（开启）"},
            {"k": "测试", "v": "周五 19:09 → 19:11"},
        ],
    },
    {
        "id": "one_tap_taxi",
        "title": "一键打车卡片",
        "tag": "life · taxi",
        "desc": "Yango 一键打车卡片，任何时间都可以触发，但出卡前会把 mock 国家码"
                "设成 PK（TAXI 规则 10011 的 ability 9 只认 PK，出厂 OOBE 是 NG 时"
                "永远不出卡；本来就是 PK 就跳过），并把规则总开关"
                "atomic_switch_item_one_click_taxi 确保为 1（被关掉时规则会被"
                "isRuleSkip 直接跳过、发事件也不判定）。发送 AppSuggestEvent"
                "（app_list=com.yandex.yango）后立刻回桌面智慧建议小部件实时检查"
                "出卡；到点还没出现，就清缓存按原步骤重试一次。支持中文 / 英文 /"
                "阿拉伯语三种系统语言下的卡片识别。",
        "module": scenario_app_suggest,
        "group": "生活服务卡片",
        "icon": "car",
        "retryable": False,
        "card_keywords": scenario_app_suggest.TAXI_KEYWORDS,
        "params": [
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 10, "min": 2, "max": 60, "unit": "秒"},
        ],
        "hidden": {"app_package": "com.yandex.yango"},
        "specs": [
            {"k": "应用", "v": "Yango"},
            {"k": "时机", "v": "任何时间"},
        ],
    },
    {
        "id": "one_tap_food",
        "title": "一键点餐卡片",
        "tag": "life · food",
        "desc": "foodpanda 一键点餐卡片，仅午餐 10:45~13:00、晚餐 17:00~19:00 出卡。"
                "把系统时间设到窗口内，再发 AppSuggestEvent"
                "（app_list=com.global.foodpanda.android），然后立刻回桌面智慧建议"
                "小部件实时检查出卡；到点还没出现，就清缓存按原步骤重试一次。"
                "支持中文 / 英文 / 阿拉伯语三种系统语言下的卡片识别。",
        "module": scenario_app_suggest,
        "group": "生活服务卡片",
        "icon": "food",
        "retryable": False,
        "card_keywords": scenario_app_suggest.FOOD_KEYWORDS,
        "params": [
            {"key": "hour", "type": "time", "label": "点餐时间", "h": 11, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 10, "min": 2, "max": 60, "unit": "秒"},
        ],
        "hidden": {"app_package": "com.global.foodpanda.android"},
        "specs": [
            {"k": "应用", "v": "foodpanda"},
            {"k": "午餐", "v": "10:45~13:00"},
            {"k": "晚餐", "v": "17:00~19:00"},
        ],
    },
    {
        "id": "transsion_work",
        "title": "传神工作卡片",
        "tag": "life · Transsioner · work",
        "group": "生活服务卡片",
        "icon": "briefcase",
        "module": scenario_transsion_work,
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_transsion_work.KEYWORDS,
        "desc": "缺少传神时从共享盘安装。切换正式环境和中国地区，检查传神前台使用时长，满 5 分钟跳过挂机，不足只补差额，"
                "再将手机调至下一个选定的周一至周五时点，发送 AppSuggestEvent 并识别桌面工作卡。"
                "已下发但没找到卡时，先刷新桌面复查。仍未显示、额度已满或遇到节假日时，自动顺延到下一个工作日的同一时段，跳过周末，重试次数不限。可随时结束。",
        "params": [
            {"key": "slot", "type": "select", "label": "工作时段", "value": "09:50",
             "options": [{"v": "09:50", "t": "上午 09:50"}, {"v": "13:30", "t": "下午 13:30"}]},
            {**LOCALE_PARAM, "value": "zh-Hans-CN", "options": [{"v": "zh-Hans-CN", "t": "简体中文"}]},
        ],
        "specs": [
            {"k": "应用", "v": "传神 Transsioner"},
            {"k": "前台时长", "v": "近 7 天满 5 分钟即跳过挂机"},
            {"k": "工作日", "v": "周一至周五，每天最多 2 张"},
        ],
    },
    {
        "id": suggestions.SMS_ID, "title": "未发送信息继续发送（17.1）",
        "tag": "短信 · 17.1", "group": "生活服务卡片", "env": "test",
        "desc": "临时开启飞行模式，使用设置中的手机号和正文测试发送失败。"
                "手机号留空使用 00000000000，正文留空自动生成。请使用测试号码。"
                "确认发送失败后返回桌面，恢复飞行模式原状态，查找「有短信未发送」。",
        "module": suggestions.Suggestion(suggestions.SMS_ID), "rule_id": 10106,
        "card_keywords": ("有短信未发送", "有短信尚未发送", "Unsent SMS", "Message not sent",
                          "Unsent message", "رسالة غير مرسلة"),
        "params": [
            {"key": "sms_phone", "type": "text", "label": "手机号", "value": "",
             "placeholder": "留空默认 00000000000"},
            {"key": "sms_body", "type": "text", "label": "发送内容", "value": "",
             "placeholder": "留空自动生成测试短信"},
        ], "no_cache_clear": True,
        "specs": [{"k": "设备", "v": "17.1 · 已插 SIM 卡 · 联网"},
                  {"k": "验收", "v": "有短信未发送 · 重新发送"}],
    },
    {
        "id": suggestions.THEME_ID, "title": "主题推荐（17.1）",
        "tag": "主题 · 17.1", "group": "生活服务卡片", "env": "test",
        "desc": "将主题和原子化模拟器切到测试环境，刷新 TCS，调至当天 10:33，"
                "息屏解锁后检查 ThemeIntent，确认桌面推荐卡。" + suggestions.DEBUG_HELP,
        "module": suggestions.Suggestion(suggestions.THEME_ID), "rule_id": 10115,
        "card_keywords": ("小组件啊哈哈", "主题推荐", "推荐主题", "Theme recommendation",
                          "Recommended theme", "سمات مقترحة", "com.transsion.theme:id/smart_suggestion_root"),
        "params": [], "no_cache_clear": True,
        "specs": [{"k": "设备", "v": "17.1 · 已插 SIM 卡 · 联网"},
                  {"k": "安装包", "v": "主题、AtomicBrain 和原子化模拟器测试包"},
                  {"k": "频控", "v": "每天 1 次，满额且桌面无卡时逐日重试，不限天数"},
                  {"k": "触发时间", "v": "当天 10:33"}],
    },
]
