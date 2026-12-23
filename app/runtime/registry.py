"""场景注册表：SCENARIOS 定义、参数声明与工厂、目录排序/补丁、SCENARIOS_BY_ID 等。

从原 main.py 按职责拆出；本模块不依赖其他运行时模块，避免循环导入。"""
from __future__ import annotations


import argparse
import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app.cards.card_art_worker as card_art_worker

import adbutils
import app.infra.app_version as app_version
_START_VERSION = app_version.VERSION
import app.infra.github_update as github_update
import app.infra.updater as updater
import app.infra.app_log as app_log
import app.cards.card_gallery as card_gallery
import app.domain.run_history as run_history
import app.cards.card_probe as card_probe
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock
import app.cards.freq_control as freq_control
import app.domain.locale_kit as locale_kit
import app.devices.locale_switch as locale_switch
import app.infra.runtime_paths as runtime_paths
import app.scenarios.scenario_alarm as scenario_alarm
import app.scenarios.scenario_airport_security as scenario_airport_security
import app.scenarios.scenario_alarm_close as scenario_alarm_close
import app.scenarios.scenario_alarm_prompt as scenario_alarm_prompt
import app.scenarios.scenario_app_suggest as scenario_app_suggest
import app.scenarios.scenario_transsion_work as scenario_transsion_work
import app.scenarios.scenario_baggage_carousel as scenario_baggage_carousel
import app.scenarios.scenario_birthday as scenario_birthday
import app.scenarios.scenario_boomplay_music as scenario_boomplay_music
import app.scenarios.scenario_visha_music as scenario_visha_music
import app.scenarios.scenario_courier as scenario_courier
import app.scenarios.scenario_cross_region as scenario_cross_region
import app.scenarios.scenario_festival as scenario_festival
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_greeting as scenario_greeting
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_anti_peek_notice as scenario_anti_peek_notice
import app.scenarios.scenario_app_lock as scenario_app_lock
import app.scenarios.scenario_train_card as scenario_train_card
import app.scenarios.scenario_power_outage as scenario_power_outage
import app.scenarios.scenario_power_outage_171 as scenario_power_outage_171
import app.scenarios.scenario_suggestion_171 as suggestions
import app.scenarios.scenario_power_outage_171_24 as scenario_power_outage_171_24
import app.scenarios.scenario_power_outage_restore_171 as scenario_power_outage_restore_171
import app.scenarios.scenario_traffic_warning_171 as scenario_traffic_warning_171
import app.scenarios.scenario_traffic_restore_171 as scenario_traffic_restore_171
import app.scenarios.scenario_water_outage_warning_171 as scenario_water_outage_warning_171
import app.scenarios.scenario_water_outage_restore_171 as scenario_water_outage_restore_171
import app.scenarios.scenario_power_restore as scenario_power_restore
import app.scenarios.scenario_power_saving as scenario_power_saving
import app.scenarios.scenario_satellite as scenario_satellite
import app.scenarios.scenario_smart_traffic as scenario_smart_traffic
import app.scenarios.scenario_storage_saving as scenario_storage_saving
import app.scenarios.scenario_storage_saving_video as scenario_storage_saving_video
import app.scenarios.scenario_abnormal_weather as scenario_abnormal_weather
import app.scenarios.scenario_summary_report as scenario_summary_report
import app.scenarios.scenario_personal_knowledge as scenario_personal_knowledge
import app.scenarios.scenario_dual_system as scenario_dual_system
import app.scenarios.scenario_worship_mode as scenario_worship_mode
import app.scenarios.scenario_battery as scenario_battery
import app.scenarios.scenario_transfer_ride as scenario_transfer_ride
import app.scenarios.scenario_train_transfer as scenario_train_transfer
import app.scenarios.scenario_train_gate as scenario_train_gate
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import Device, UiError, ScenarioStopped


SCENARIO_MAX_SEC = 40 * 60  # 看门狗：场景最长跑 40 分钟（闹钟卡需等 20 分钟出卡）


# 场景注册表：前端左侧列表按此渲染，POST /api/scenario/<id> 按此分发。
# params 用声明式描述，前端据此动态生成参数行（time 类型会拆出 hour/minute 两个输入）。
# 新增场景时还可以按需加几个可选字段（都不写也能正常工作）：
#   group      左侧目录分组名；不写则按 id 前缀推断（festival_* → 节日祝福卡片，其余 → 重要日卡片）
#   retryable  卡片未触发时是否提供「下月同日重跑」；不写则节日场景 False、其余 True
#   icon       卡片图标键：cake / heart / exam / ticket / pin / lantern / spark / calendar / gift / star / clock ...
#   accent     保留字段，前端目前按 group 自动配色
#   card_keywords  卡片认领文案（见下）
#
# card_keywords 怎么用
# --------------------
# 场景跑完不再弹「卡片出来了吗」让人点，而是拿这串关键词去设备上自动认卡
# （card_probe：先看锁屏原子卡片，再回桌面翻智慧建议轮播）。命中就截图存进
# 卡片库、算这一轮成功。
#
# 写法约定：
#   * **具体的放前面**：先写卡片标题里的固定片段（如 "幸运四叶草"），
#     再退到更泛的词；顺序就是匹配优先级。
#   * 能跨语言就都写上：卡片文案跟着系统语言走，只写中文在英语/阿拉伯语
#     环境下必然认不出。
#   * 也可以写成 `lambda r: (...)`：卡片标题里带随机名字时（如 Bday110792）
#     要等场景跑到一半才知道，交给回调按 `r.card_hint` 现算。
#   * 不写这个字段 = 这个场景不做自动识别（回调直接放行，行为同以前）。

# 重要日类卡片的认领文案，按「卡片类型」分三组。
#
# 这些卡大多是**锁屏卡片**：标题里带这一轮随机生成的名字（Bday110792 之类），
# 副标题随卡片不同而不同。所以主判据一律用 `r.card_hint`（场景跑到一半把
# 名字写进来），拿不到再退到各类型的固定文案。
#
# 为什么按类型分：策划案卡是「xx·生日 · 3 天后」、考前提醒是「考试还有 3 天」
# 这类，跟祝福卡的「今天是xx / 抽取你的幸运四叶草」完全不重叠；用一套通用
# 词会把「没出卡」误判成「出了别的卡」。
GREETING_CARD_KEYWORDS = (
    "今天是", "幸运四叶草", "抽取你的", "四叶草", "祝你顺利", "clover",
    # 中文机实测：嗨，BdayNNNNNN快乐！ / 生成视频
    "快乐", "生成视频",
    # 英文机实测：Happy BdayNNNNNN！ / Generate Video
    "Happy", "Generate Video",
    # 阿拉伯语机实测：كل عام وأنت بخير（祝你安好）/ إنشاء فيديو（生成视频）
    # 注意不要把「عيد ميلاد」（生日）放进来：策划案卡的阿语标题也带这个词，
    # 放进来会让生日策划案被 greeting 组误命中。
    "كل عام", "عام وأنت بخير", "إنشاء فيديو",
)
# 策划案卡（生日/纪念日/考试前 3 天）：文案形如「xx·生日 · 3 天后」
PLAN_CARD_KEYWORDS = (
    "天后", "策划案", "还有 3 天", "3 天后", "days later", "in 3 days",
    "birthday plan", "upcoming",
    # 阿拉伯语文案：بعد 3 أيام（3 天后）/ خطة（计划）
    "بعد 3 أيام", "بعد ثلاثة أيام", "خطة", "قادم",
)
# 追星 / 重要日提醒类：文案更泛，靠名字 + 通用词兜底
#
# 【不要往这里加 "today"】英文机的「Good Morning」晨报卡文案是
# 「Be gentle with yourself and everything around you today.」/
# 「Go for it today!」，都含 today —— 加了就会把晨报卡认成重要日卡片，
# 实测已经踩过：collect_id.py 采到的 en_important_day / en_show_day
# 两张图打开全是 Good Morning 晨报卡。英文侧一律靠 card_hint 里的
# ASCII 名字（BdayNNNNNN）命中，不再加泛化词。
REMINDER_CARD_KEYWORDS = (
    "今天是", "提醒", "重要日", "观演", "追星", "演出", "reminder",
    # 阿拉伯语文案：تذكير（提醒）/ اليوم（今天）/ حدث（活动）
    "تذكير", "اليوم", "حدث", "مهم",
)


def important_day_keywords(kind: str):
    """按卡片类型造一个 callable：优先本轮随机名字，再退到该类型的固定文案。"""
    fallbacks = {
        "greeting": GREETING_CARD_KEYWORDS,
        "plan": PLAN_CARD_KEYWORDS,
        "reminder": REMINDER_CARD_KEYWORDS,
    }[kind]

    def _kw(r) -> tuple[str, ...]:
        name = (getattr(r, "card_hint", "") or "").strip()
        own = (name,) if name else ()
        return own + fallbacks

    return _kw


# 兼容旧名字（exam_greeting 等场景已用）
greeting_keywords = important_day_keywords("greeting")

# 时间管理三张卡片的触发方式：真实触发要改系统时间 + 建/关闹钟 + 息屏等待；
# Mock 触发靠 TransAtomicBrain 调试页一键注入事件，几秒钟出卡。
METHOD_OPTIONS = [
    {"v": "real", "t": "真实触发（改时间 + 建闹钟）"},
    {"v": "mock", "t": "Mock 触发（TransAtomicBrain 一键出卡）"},
]

# 触发前要求手机使用哪种系统语言。选中的值会在跑场景之前写进
# `settings put system system_locales` 并重启一次（约 1~2 分钟），
# 让整轮触发都在同一种界面语言下进行。和当前语言一致时自动跳过重启。
LOCALE_OPTIONS = [{"v": code, "t": name} for code, name in locale_kit.TRIGGER_LOCALES]
METHOD_PARAM = {"key": "method", "type": "select", "label": "触发方式",
                "value": "real", "options": METHOD_OPTIONS}
LOCALE_PARAM = {"key": "locale", "type": "select", "label": "触发语言",
                "value": locale_kit.DEFAULT_LOCALE, "options": LOCALE_OPTIONS}

# 生活卡片（导航 / 听歌 / 视频 / 音乐 / 听书）：七张卡走同一条触发链路
# （AppSuggestEvent → atomicbrain 规则引擎 → 桌面智慧建议小部件），
# 差异全在 scenario_life_card.CARDS 里，这里只负责把它们暴露给前端。
_WAIT_PARAM = {"key": "wait_sec", "type": "number", "label": "实时检查",
               "value": 20, "min": 5, "max": 120, "unit": "秒"}
_ACCUM_PARAM = {"key": "accum_min", "type": "number",
                "label": "补前台时长（0 = 按差额自动算）",
                "value": 0, "min": 0, "max": 60, "unit": "分钟"}
_MUSIC_HEADSET_PARAM = {
    "key": "headset", "type": "select", "label": "耳机模式", "inline": True,
    "value": "disconnected", "options": [
        {"v": "disconnected", "t": "不带耳机"},
        {"v": "connected", "t": "带耳机"},
    ],
}

# 音乐卡用哪个 App 发推荐事件。留空 = 自动，按「网易云 → 酷狗 →
# YouTube Music」挑第一个已装的；一个都没装就按同样顺序去共享盘找包安装。
# 为什么要让用户选：规则 10043 的白名单是「任一个都行」，原来写死 YouTube
# Music 且已装就直接用，国内机器上它经常装着但打不开（没网/没登录），
# 用户明明在用网易云，卡片却推荐一个点不开的 App。
#
# 选中的包名同时决定两件事：发 AppSuggestEvent 时 app_list 里传谁，以及
# **卡片点开后跳到哪个 App**（实测点击走的是 brain 的推断结果，跟 TPK 里
# 写的 packageName 无关）。所以这里选网易云就必须真的装上网易云。
#
# 10043 白名单（95 条）里有 com.netease.cloudmusic / com.kugou.android /
# com.google.android.apps.youtube.music。酷我因官方包名与固件白名单不一致已取消。
# 注意 com.tencent.qqmusic 不在这条白名单里（它走 10044），别加进来。
_MUSIC_PKG_PARAM = {
    "key": "pkg", "type": "select", "label": "用哪个 App",
    "value": "",
    "options": [
        {"v": "", "t": "自动（优先网易云音乐）"},
        {"v": "com.netease.cloudmusic", "t": "网易云音乐"},
        {"v": "com.kugou.android", "t": "酷狗音乐"},
        {"v": "com.google.android.apps.youtube.music", "t": "YouTube Music"},
    ],
}

# 视频卡用哪个 App 发推荐事件。留空 = 自动，按「抖音 → B 站 → 快手 → 腾讯
# 视频 → 爱奇艺 → 优酷 → YouTube」挑第一个已装的。
# 理由和音乐卡一样：10102 的 ability 9 是白名单「任一个都行」，原来写死
# com.google.android.youtube 且已装就直接用，国内机器上它经常装着但打不开，
# 用户明明在用抖音/B站，卡片却推荐一个点不开的 App。
# 下面每个包都逐条核对过在 10102 的白名单里（白名单共 59 条）。
_VIDEO_PKG_PARAM = {
    "key": "pkg", "type": "select", "label": "用哪个 App",
    "value": "",
    "options": [
        {"v": "", "t": "自动（优先国内 App）"},
        {"v": "com.ss.android.ugc.aweme", "t": "抖音"},
        {"v": "tv.danmaku.bili", "t": "哔哩哔哩"},
        {"v": "com.smile.gifmaker", "t": "快手"},
        {"v": "com.tencent.qqlive", "t": "腾讯视频"},
        {"v": "com.qiyi.video", "t": "爱奇艺"},
        {"v": "com.youku.phone", "t": "优酷"},
        {"v": "com.google.android.youtube", "t": "YouTube"},
        {"v": "com.instagram.android", "t": "Instagram"},
    ],
}


# 「播放中怎么办」：PD 规定能力 57（media playing）不满足就不出卡。默认不替用户
# 暂停正在播放的视频（发媒体键会把小窗视频关掉），只把拦截原因报出来；用户显式
# 选「自动暂停播放后出卡」时才发媒体键并重试。
_VIDEO_STOP_PARAM = {
    "key": "stop_playback", "type": "select", "label": "播放中怎么办",
    "value": "",
    "options": [
        {"v": "", "t": "不暂停（按 PD 规则，播放中不出卡）"},
        {"v": "auto", "t": "自动暂停播放后出卡（会打断正在播放的视频）"},
    ],
}


# 「第几次触发」：给所有带频控的卡片用。
#
# 为什么要它：频控计数（ability 21/22/35/43）存在设备里，同一个卡在一个周期内
# 只投一次。以前的做法是「跑失败了再问用户要不要下个月」——用户既不知道
# 已经触发过几次，也没法主动指定「我要测第 2 次」。这里把次数摊开成参数：
# 选 1 就是当天正常跑，选 2/3 就是开局先把设备日期推过相应周期（等于「这个
# 周期已用过」），自动挡则按 freq_control.SCENARIO_FREQ 的阶梯从 1 开始试。
TRIGGER_NO_PARAM = {
    "key": "trigger_no", "type": "select", "label": "第几次触发",
    "value": "1",
    "options": [
        {"v": "1", "t": "第 1 次（当天，默认）"},
        {"v": "2", "t": "第 2 次（先顺延一个周期）"},
        {"v": "3", "t": "第 3 次（再顺延一个周期）"},
        {"v": "0", "t": "自动（没出卡就自己顺延重试）"},
    ],
}

# 自动重试开关 + 上限。默认开：用户点一次「一键运行」就想要结果，
# 不该再让他盯着失败弹窗点第二次。
AUTO_RETRY_PARAM = {
    "key": "auto_retry", "type": "select", "label": "没出卡时",
    "value": "1",
    "options": [
        {"v": "1", "t": "自动换时间重试（推荐）"},
        {"v": "0", "t": "只跑一次，失败就报原因"},
    ],
}


def _life_card(*, cid: str, title: str, tag: str, desc: str, icon: str,
               card: str, keywords, params: list, specs: list) -> dict:
    """拼一个生活卡片场景（字段顺序和其它场景保持一致）。"""
    item = {
        "id": cid,
        "title": title,
        "tag": tag,
        "desc": desc,
        "module": scenario_life_card,
        "group": "生活",
        "icon": icon,
        "retryable": False,
        "card_keywords": keywords,
        "params": params,
        "hidden": {"card": card},
        "specs": specs,
    }
    return item


def _train_card(*, cid: str, title: str, tag: str, desc: str, kind: str,
                supported: bool, params: list, specs: list) -> dict:
    """拼一个火车卡片场景。

    火车卡不走 AppSuggestEvent 规则，而是「写 12306 短信 → 感知器解析入库 →
    派发 TimeTickEvent 驱动 checkTrain」这条独立链路，所以不能用 _life_card。
    国内管线开关（persist.sys.fans.support）现在由 trip_environment.ensure_fans_pipeline()
    在 root 机上自动补写，所以不再按 ROM 版本预判能不能跑；supported=False
    只是历史分支，当前没有调用点。
    """
    item = {
        "id": cid,
        "title": title,
        "tag": tag,
        "desc": desc,
        "module": scenario_train_card,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_card.CARD_KEYWORDS,
        "params": params,
        "hidden": {"kind": kind},
        "specs": specs,
    }
    if not supported:
        item["unsupported_note"] = (
            "这台设备打不开国内管线（persist.sys.fans.support 既不是 1，"
            "adb 也不是 root，补不上）。接驳卡与退票/停运都走 "
            "TrainChinaUtils 那条国内管线，会被 "
            "EventManager.shouldRunChinaTrainPipeline() 整条拦掉。"
        )
    return item


# 「用哪个 App 承接接驳」：接驳卡底部那两个按钮真的靠滴滴 / 支付宝的包名跳转，
# 所以「只看某一种形态」和「设备上装了什么」是同一件事，得让用户能选。
# 空值不提交（前端 collectParams 跳过空串）= 按设备现状复刻真实链路。
TRIGGER_APP_PARAM = {
    "key": "trigger_app", "type": "select", "label": "用哪个 App 承接",
    "value": "",
    "options": [
        {"v": "", "t": "自动（照设备现状，＝真实链路）"},
        {"v": "didi", "t": "只要滴滴 → 底部只剩「打车」"},
        {"v": "alipay", "t": "只要支付宝 → 底部只剩「公交地铁」"},
        {"v": "both", "t": "两个都装 → 两个按钮都显示"},
        {"v": "none", "t": "都不装 → 有些机器根本不出卡"},
    ],
}

# 只留一个 App 时，另一个要不要卸掉。
# 为什么需要：直投可以硬塞 pageId，所以「看某一页」不必真卸；但真实链路是
# 靠 isAppInstalled 选页的，两个都装着时永远出「两个按钮」那一版。
DROP_OTHER_PARAM = {
    "key": "drop_other", "type": "select", "label": "另一个 App",
    "value": "1",
    "options": [
        {"v": "1", "t": "卸掉（真实链路也会切成这一页）"},
        {"v": "0", "t": "留着（只切渲染页，点按钮仍可能跳不过去）"},
    ],
}

# 易安检卡只跟支付宝有关：规则 10099 的「app installed check」只列了
# com.eg.android.AlipayGphone，卡片上 onClickCard 与 onClickReserve 也都是
# alipays:// deeplink。所以这里没有滴滴、也没有「另一个 App」，只有装/卸/不管。
# 键名沿用 trigger_app，后端 scenario_airport_security 直接转给
# transfer_apps.resolve_alipay（它认 ALIPAY_TRIGGERS = ("", "alipay", "none")）。
ALIPAY_APP_PARAM = {
    "key": "trigger_app", "type": "select", "label": "支付宝",
    "value": "alipay",
    "options": [
        {"v": "", "t": "不动设备（直投照样出卡）"},
        {"v": "alipay", "t": "确保装着"},
        {"v": "none", "t": "卸掉 → 真实链路出不了卡、点了也没反应"},
    ],
}


def _notice_171_card(sid: str, title: str, module, group: str, icon: str,
                     country: str, city: str, region_note: str) -> dict:
    """Register a 17.1 notice card with the same inputs as its run() function."""
    notice_type = module.SPEC["notice_type"]
    if isinstance(notice_type, tuple):
        notice_type = notice_type[0]
    return {
        "id": sid, "title": title, "tag": f"公告 · 17.1 · {notice_type}",
        "desc": "自动切换测试环境，设置 Mock 地区，拉取真实公告并读取展示时间窗；"
                "将手机时间调到窗口中间，亮屏后确认智慧建议实卡。",
        "module": module, "group": group, "icon": icon, "retryable": False,
        "card_keywords": module.SPEC["keywords"],
        "params": [
            {"key": "country", "type": "text", "label": "国家码", "value": country},
            {"key": "county", "type": "text", "label": "County", "value": ""},
            {"key": "city", "type": "text", "label": "City", "value": city},
            {"key": "area", "type": "text", "label": "Area", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "每次等待公告", "value": 35,
             "min": 20, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "系统", "v": "17.1"},
            {"k": "测试数据", "v": region_note},
            {"k": "验收", "v": "公告展示窗口内的智慧建议实卡"},
            {"k": "运行后", "v": "保留展示时间，可从设备面板恢复自动校时"},
        ],
    }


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
    _life_card(
        cid="navi_amap_widget",
        title="导航卡片（高德通勤）",
        tag="life · navigation · amap",
        desc="桌面智慧建议里的高德通勤卡：查路线 / 回家 / 去公司。"
                "触发条件是四条同时满足 —— 高德已装、工作日、07:00~10:00 或 "
                "17:00~19:00、高德前台累计满 30 分钟（最近 7 天）。"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent"
                "（app_list=com.autonavi.minimap）；前台时长不够时会保持高德"
                "前台把时长攒够（这一步只能真等，跳系统时间刷不出来）。"
                "另外规则要求 country=CN，不是 CN 时自动用厂商调试页设 mock 国家码。",
        icon="navigation",
        card="navi",
        keywords=scenario_life_card.NAVI_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "高德地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10057 / map_widget"},
        ],
    ),
    _life_card(
        cid="navi_tencent_widget",
        title="导航卡片（腾讯通勤）",
        tag="life · navigation · tencent",
        desc="桌面智慧建议里的腾讯地图通勤卡：回家 / 设置家 / 去公司 / 设置公司。\n"
                "触发条件与高德通勤卡一致 —— 腾讯地图已装、工作日、\n"
                "07:00~10:00 或 17:00~19:00、腾讯地图前台累计满 30 分钟（最近 7 天）。\n"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent\n"
                "（app_list=com.tencent.map）；前台时长不够时保持腾讯地图前台攒够。",
        icon="navigation",
        card="tencent_navi",
        keywords=scenario_life_card.TENCENT_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "腾讯地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10062 / map_widget"},
        ],
    ),
    _life_card(
        cid="navi_baidu_widget",
        title="导航卡片（百度通勤）",
        tag="life · navigation · baidu",
        desc="桌面智慧建议里的百度地图通勤卡：现在打车（预计 N 分钟接驾）/ 回家 / 去公司。\n"
                "触发条件与高德/腾讯通勤卡一致 —— 百度地图已装、工作日、\n"
                "07:00~10:00 或 17:00~19:00、百度地图前台累计满 30 分钟（最近 7 天）。\n"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent\n"
                "（app_list=com.baidu.BaiduMap）；前台时长不够时保持百度地图前台攒够。",
        icon="navigation",
        card="baidu_navi",
        keywords=scenario_life_card.BAIDU_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "百度地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10059 / map_widget"},
        ],
    ),
    _life_card(
        cid="qqmusic_played_widget",
        title="听歌卡片（QQ 音乐）",
        tag="life · music · qqmusic",
        desc="通过 QQ 音乐使用习惯触发桌面智慧建议。带耳机时先连接蓝牙或有线耳机，"
             "再由系统检查当前时段的常用记录和前台时长。",
        icon="music",
        card="qqmusic",
        keywords=scenario_life_card.QQMUSIC_KEYWORDS,
        params=[_MUSIC_HEADSET_PARAM, _WAIT_PARAM, _ACCUM_PARAM],
        specs=[
            {"k": "应用", "v": "QQ 音乐"},
            {"k": "时机", "v": "音乐未在播放；带耳机时需符合常用时段"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "不带耳机 10044 / 带耳机 10023"},
        ],
    ),
    _life_card(
        cid="video_recent_widget",
        title="通用视频卡片",
        tag="life · video",
        desc="桌面智慧建议里的通用视频卡（「为你推荐 / 精彩视频」）：基于用户"
                "使用视频 App 的习惯推荐，当前没在播放视频时出卡。发 "
                "AppSuggestEvent（app_list 取白名单里已装的那个视频 App）后"
                "回桌面实时找卡；每天上限 2 次、置顶 15 分钟、距上次出卡要隔 "
                "2 小时。用哪个 App 可以在参数里选，默认优先国内 App。"
                "播放中（能力 57）默认直接报拦截、不打断你的视频；要在播放中出卡，"
                "可在参数「播放中怎么办」里选「自动暂停播放后出卡」。",
        icon="video",
        card="video",
        keywords=scenario_life_card.VIDEO_KEYWORDS,
        params=[_WAIT_PARAM, _VIDEO_PKG_PARAM, _VIDEO_STOP_PARAM],
        specs=[
            {"k": "应用", "v": "白名单任一（抖音 / B站 / 快手 / 腾讯视频…）"},
            {"k": "时机", "v": "不在播放 + 10:00~22:00"},
            {"k": "播放中", "v": "能力 57 拦下即不出卡，默认不暂停你的视频"},
            {"k": "规则", "v": "10102 / video_recommend"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "出卡间隔", "v": "距上次至少 2 小时（能力 21）"},
        ],
    ),
    _life_card(
        cid="music_recent_widget",
        title="通用音乐卡片",
        tag="life · music",
        desc="桌面智慧建议里的通用音乐卡（「为你推荐 / 专属音乐」）。可以指定音乐 App。"
             "不带耳机时按所选 App 投递推荐事件；带耳机时固件还会按当前时段的使用习惯选 App，"
             "若选中其他 App 会明确报错。",
        icon="music",
        card="music",
        keywords=scenario_life_card.MUSIC_KEYWORDS,
        params=[_MUSIC_HEADSET_PARAM, _WAIT_PARAM, _MUSIC_PKG_PARAM],
        specs=[
            {"k": "应用", "v": "网易云 / 酷狗 / YouTube Music；没装会自动从共享盘装"},
            {"k": "时机", "v": "不在播放 + 10:00~22:00"},
            {"k": "规则", "v": "不带耳机 10043 / 带耳机 10042"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "出卡间隔", "v": "距上次至少 2 小时（能力 21）"},
        ],
    ),
    _life_card(
        cid="ximalaya_audiobook_widget",
        title="听书卡片（喜马拉雅）",
        tag="life · audiobook · ximalaya",
        desc="桌面智慧建议里的喜马拉雅听书卡：展示最近订阅的听书内容，"
                "没有订阅时兜底显示「暂无已订阅的专辑 / 发现专辑」。"
                "触发条件：喜马拉雅已装 + 前台累计满 30 分钟（最近 7 天）+ "
                "country=CN + 中文。两次间隔至少 2 小时，每天最多 2 次，需 TCS 放行听书意图。会自动从网络共享路径装包，发 "
                "AppSuggestEvent（app_list=com.ximalaya.ting.android）；"
                "时长不够时保持前台攒够（结尾按 HOME 让 brain 结算会话）。",
        icon="headphones",
        card="audiobook",
        keywords=scenario_life_card.AUDIOBOOK_KEYWORDS,
        params=[_WAIT_PARAM, _ACCUM_PARAM],
        specs=[
            {"k": "应用", "v": "喜马拉雅"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10056 / audiobook"},
            {"k": "安装包", "v": "共享盘 Ximalaya_android.apk"},
        ],
    ),
    _train_card(
        cid="train_first_show",
        title="火车出发提醒",
        tag="train · 12306 · sms",
        desc="写一条 12306 购票短信（G12 上海虹桥→北京南 10:00），"
             "把系统时间挪到发车前 6 小时内让感知器解析入库，"
             "再跳到发车前 3 小时那一分钟派发 TimeTickEvent，"
             "桌面智慧建议出现「G12 / 上海虹桥 → 北京南 / 10:00」。"
             "云端车次接口不可用时默认改用离线兜底车次（只凭短信出卡，卡片不含检票口/晚点信息）。",
        kind="first",
        supported=True,
        params=[
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 25, "min": 5, "max": 120, "unit": "秒"},
            {"key": "offline_fallback", "type": "select", "label": "云端不可用时",
             "value": "1",
             "options": [{"v": "1", "t": "离线兜底继续出卡（推荐）"},
                         {"v": "0", "t": "严格：直接报错"}]},
            {"key": "day_offset", "type": "number", "label": "目标日期往后挪",
             "value": 0, "min": 0, "max": 30, "unit": "天"},
        ],
        specs=[
            {"k": "车次", "v": "G12 上海虹桥→北京南"},
            {"k": "发车", "v": "每天 10:00"},
            {"k": "出卡时机", "v": "发车前 3 小时"},
            {"k": "发件人", "v": "12306（已自动开 fans）"},
        ],
    ),
    _train_card(
        cid="train_change",
        title="火车改签提醒",
        tag="train · 12306 · change",
        desc="改签短信模板，姓名用「莓兔冻」。同样在发车前 6 小时内写短信入库，"
             "再跳到发车前 3 小时派发 TimeTickEvent 出卡。"
             "注意：TrainUtils 判重只看车次号、不看日期，"
             "上一趟 G12 还留在 TRAIN_SET 里会直接 has cache 丢弃，"
             "模块会先把时间推过旧行程 1 小时触发过期清理再重试。",
        kind="change",
        supported=True,
        params=[
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 25, "min": 5, "max": 120, "unit": "秒"},
            {"key": "day_offset", "type": "number", "label": "目标日期往后挪",
             "value": 0, "min": 0, "max": 30, "unit": "天"},
        ],
        specs=[
            {"k": "车次", "v": "G12 上海虹桥→北京南"},
            {"k": "短信", "v": "改签成功模板"},
            {"k": "出卡时机", "v": "发车前 3 小时"},
            {"k": "判重", "v": "只看车次号"},
        ],
    ),
    {
        "id": "train_transfer_ride",
        "title": "火车出发接驳",
        "tag": "train · transfer · ride · shuttle",
        "desc": "火车待出行接驳卡：桌面智慧建议出现「火车将发车 / 可选择适合你的抵达方式 / "
                "打车 · 公交地铁」。它跟航班抵达后的接驳建议卡是**同一个 TPK 40503**，"
                "「火车将发车」这句文案本来就写在 TPK 的 i18n 里（train_arrived），"
                "只是把 tvTitle 换成它。走 mock 直投：TACS 按 serviceId=40503 加载 TPK "
                "渲染成卡，渲染字段是 tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel。"
                "火车真实链路依赖国内管线（persist.sys.fans.support=1），"
                "root 机上由本程序自动 setprop 打开，不需要出厂 FANS 版。"
                "直投不受设备规则门槛影响 —— "
                "TransferRideIntent 里没有 IS_FANS_ROM 引用。"
                "真机实测第 0 屏就露出，卡片本体 (611,213)-(1153,801)。"
                "选页规则跟航班版完全一样：反编译里 TransferRideIntent.resolvePageId() "
                "按滴滴 / 支付宝装没装挑 index / index_taxi_only / index_transit_only，"
                "都不装就返回 null 不出卡；两个按钮也分别靠这两个 App 的包名跳转。"
                "所以这里同样有「用哪个 App 承接」可以手动装/卸。",
        "module": scenario_train_transfer,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_transfer.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
            {"key": "offline_fallback", "type": "select", "label": "云端不可用时",
             "value": "1",
             "options": [{"v": "1", "t": "离线兜底继续出卡（推荐）"},
                         {"v": "0", "t": "严格：直接报错"}]},
            TRIGGER_APP_PARAM,
            DROP_OTHER_PARAM,
        ],
        "specs": [
            {"k": "主路", "v": "MockIntentEvent 直投 40503"},
            {"k": "文案", "v": "TPK train_arrived"},
            {"k": "选页", "v": "按滴滴 / 支付宝装没装自动挑"},
            {"k": "App", "from": "trigger_app"},
            {"k": "限制", "v": "真实链路需 root（自动开国内管线）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "train_gate_change",
        "title": "火车检票口变更",
        "tag": "train · ticket gate · change · 变更",
        "desc": "一键运行会自动切换并确认正式云环境，写入 12306 短信建立常态卡，然后等待正式环境公布新检票口并识别变更卡。不做测试接口覆盖，也不使用 mock 直投。",
        "module": scenario_train_gate,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_gate.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "正式环境真实短信 + 等待新检票口（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "train_no", "type": "text", "label": "车次", "value": "", "placeholder": "留空自动选车"},
            {"key": "train_station", "type": "text", "label": "出发站", "value": "", "placeholder": "随车次自动选择"},
            {"key": "travel_date", "type": "text", "label": "出发日期（留空当天）", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 60, "min": 60, "max": 180, "unit": "秒"},
        ],
        "specs": [
            {"k": "主路", "v": "短信 + 检票口更新"},
            {"k": "页", "v": "index_ticket_gate_change.json"},
            {"k": "黄标", "v": "tvGateChangeChip（#33FF5F0F）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "train_gate",
        "title": "火车检票口提醒",
        "tag": "train · ticket gate · normal",
        "desc": "火车卡的另一种 UI：同样「D7923 / 09:30 重庆西」，底部那块半透明"
                "面板里只有「B15 / 检票口」，**没有橙黄色的「变更」小方块**。"
                "它是 TPK 49171 的常态页 index_ticket_gate.json —— 和「检票口变更」"
                "那张是同一张卡的两种形态，差别只有 data 块里四个 delay_* 字段"
                "（visible+橙底 vs gone+透明）。真实链路里，"
                "TrainChinaCardPublisher.sendGateTrainIntent(Z) 的 Z=false 就走这一页："
                "12306 短信解析出车次/检票口之后第一次出卡是常态，"
                "只有检票口真的变了才会补一张「变更」。国内管线由本程序在 root 机上"
                "自动打开（persist.sys.fans.support=1），不要求出厂 FANS 版。",
        "module": scenario_train_gate,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        # 与 scenario_train_gate.CARD_KEYWORDS_NORMAL 保持一致：阿语卡面上
        # 写的是「بوابة التذكرة（检票口）/ تشونغتشينغ الغربية（重庆西）」，
        # 只靠车次 D7923 一个字串兜不住（识别是纯子串匹配）。
        "card_keywords": scenario_train_gate.CARD_KEYWORDS_NORMAL,
        "hidden": {"change": False},
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
        ],
        "specs": [
            {"k": "主路", "v": "直投 49171 + pageId 切页"},
            {"k": "页", "v": "index_ticket_gate.json"},
            {"k": "黄标", "v": "无（delayVisibility=gone）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "visha_music_suggest",
        "title": "Visha 音乐建议",
        "tag": "life · visha",
        "desc": "自动定位 2×2 智慧建议，出卡后截图入库。当天额度用满时顺延一天。",
        "module": scenario_visha_music,
        "group": "生活",
        "icon": "music",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_visha_music.CARD_KEYWORDS,
        "params": [
            {"key": "headset", "type": "select", "label": "耳机状态",
             "value": "disconnected", "options": [
                 {"v": "connected", "t": "模拟已连接（TOP8）"},
                 {"v": "disconnected", "t": "模拟未连接（TOP2 / 习惯时段）"},
                 {"v": "keep", "t": "保留手机实际状态"},
             ]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "应用", "v": "Visha（com.transsion.magicshow），当前实测无需登录"},
            {"k": "资格", "v": "近 30 天收藏 / 分享 / 搜索 ≥3 次；无需登录"},
            {"k": "宿主", "v": "现有 2×2 智慧建议；不自动添加小部件"},
            {"k": "频控", "v": "每天 2 次，两种触发方式共用"},
        ],
    },
    {
        "id": "boomplay_recent_music",
        "title": "最近音乐卡片",
        "tag": "boomplay · music",
        "desc": "Boomplay 随机播放一首海外音乐约 10 秒，mock 发 AppSuggestEvent"
                "（app_list=com.afmobi.boomplayer）；再打开系统蓝牙、"
                "mock 发 HEADSET_PLUG（state=1,type=1）连上耳机，卡片即出现。"
                "重触发前先把时间拨到 2 小时后或隔天（每天上限 2 次、冷却 2 小时）。",
        "module": scenario_boomplay_music,
        "group": "BoomPlay",
        "icon": "music",
        "retryable": False,
        "card_keywords": ("最近播放", "Boomplay", "boomplay", "音乐", "music", "recently played",
                          "تشغيل حديث", "موسيقى", "تم تشغيله مؤخرًا"),
        "params": [
            {"key": "gap", "type": "select", "label": "间隔（频率控制）",
             "value": "2h",
             "options": [
                 {"v": "2h", "t": "2 小时后（过冷却）"},
                 {"v": "next_day", "t": "隔天（重置每日额度）"},
                 {"v": "skip", "t": "不改时间（首次触发）"},
             ]},
            {"key": "wait_sec", "type": "number", "label": "等待卡片",
             "value": 30, "min": 5, "max": 300, "unit": "秒"},
            {"key": "play_sec", "type": "number", "label": "播放时长",
             "value": 10, "min": 3, "max": 120, "unit": "秒"},
        ],
        "hidden": {"app_package": "com.afmobi.boomplayer"},
        "specs": [
            {"k": "应用", "v": "Boomplay"},
            {"k": "mock 事件", "v": "AppSuggestEvent + HEADSET_PLUG"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "触发冷却", "v": "2 小时"},
        ],
    },
    {
        "id": "satellite_call",
        "title": "卫星通话卡片",
        "tag": "tips · satellite",
        "desc": "先确认 ro.tr_telephony.satellite.support=1（目前只有 X6766 满足）；"
                "清掉原子化模拟器 com.transsion.atomicbrain，断网再重连；日期推到 "
                "3 天后（>72h）、时间设 09:59:30 等 TimeTick 自然跨过 10:00。"
                "注意规则 10003 还要求 ability 15（已展示 3 次）与 17（联网 >3 天），"
                "真机通常卡在这两条，桌面不一定会出卡。",
        "module": scenario_satellite,
        "group": "玩机技巧卡片",
        "icon": "satellite",
        "retryable": False,
        "card_keywords": ("卫星通话", "卫星", "satellite", "Satellite",
                          "مكالمة عبر القمر الصناعي", "قمر صناعي"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "10点后等待",
             "value": 75, "min": 65, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "支持", "v": "satellite.support=1（仅 X6766）"},
            {"k": "联网", "v": "3 天（>72h）"},
            {"k": "时间", "v": "10:00（09:59:30 起等）"},
        ],
    },
    {
        "id": "monthly_summary",
        "title": "月度总结卡片",
        "tag": "summary · monthly",
        "desc": "把系统时间调到下个月的第二个周一上午 08:59，息屏等待 60 秒，"
                "上滑解锁后等待 1-2 分钟，桌面出现月度总结体验报告卡片。",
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
            {"k": "日期", "v": "下个月第二个周一"},
            {"k": "时间", "v": "08:59"},
            {"k": "息屏", "v": "60s"},
        ],
    },
    {
        "id": "yearly_summary",
        "title": "年度总结卡片",
        "tag": "summary · yearly",
        "desc": "把系统时间调到当年 12月25日上午 08:59，息屏等待 60 秒，"
                "上滑解锁后等待 1-2 分钟，桌面出现年度总结体验报告卡片。",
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
    _notice_171_card("power_outage_restore_171", "停电恢复卡片（17.1）",
                     scenario_power_outage_restore_171, "停电建议", "bolt",
                     "PH", "San Pablo City", "PH / Nagcarlan、San Pablo City、Rizal"),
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
    {
        "id": "enable_app_lock",
        "title": "开启应用锁",
        "tag": "privacy · app lock · 应用锁",
        "desc": "手机联网后启动白名单银行应用 com.wave.personal，验证未开启应用锁时的提醒。"
                "第 1 次在基准日期后 3 天、第 2/3 次分别在上一次提醒后 7/30 天触发。默认走真实规则链路，"
                "不回退、不兜底：当日满额逐日顺延，其它未放行最多试 3 天，"
                "仍不出卡就报错并说明卡在哪；设备端三次提醒额度用完后直接提示重置手机。"
                "只想把卡片渲染出来看效果，可把「触发方式」切到「直投渲染」。"
                "场景只启动应用，不会输入账户信息；每次运行后恢复自动校时。",
        "module": scenario_app_lock,
        "group": "隐私合规",
        "icon": "lock",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_app_lock.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实规则触发（推荐）"},
                         {"v": "mock", "t": "直投渲染（不改时间·不消耗额度）"}]},
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（基准日后 3 天）"},
                 {"v": "2", "t": "第 2 次（上次提醒后 7 天）"},
                 {"v": "3", "t": "第 3 次（上次提醒后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "触发", "v": "联网后启动白名单应用 com.wave.personal"},
            {"k": "节点", "v": "第 1 次 基准日后 3 天；第 2·3 次 上次提醒后 7·30 天"},
            {"k": "额度", "v": "总共 3 次 · 用完提示重置手机"},
            {"k": "重试", "v": "当日满额逐日顺延，其它未放行最多试 3 天"},
        ],
    },
    {
        "id": "enable_dual_system",
        "title": "开启双系统",
        "tag": "privacy · dual system · xhide · vault · 双系统",
        "desc": "手机联网后打开 X6766 的 XHide/Vault 功能，验证未开启双系统时的提醒。"
                "第 1 次在基准日期后 3 天、第 2/3 次分别在上一次提醒后 7/30 天触发。默认走真实规则链路，"
                "不回退、不兜底：当日满额逐日顺延，其它未放行最多试 3 天，"
                "仍不出卡就报错并说明卡在哪；设备端三次提醒额度用完后直接提示重置手机。"
                "只想把卡片渲染出来看效果，可把「触发方式」切到「直投渲染」。"
                "若 Vault 首次使用要求设置密码，请先在手机上完成初始化；场景不会代设密码。"
                "每次运行后恢复自动校时。",
        "module": scenario_dual_system,
        "group": "隐私合规",
        "icon": "layers",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_dual_system.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实规则触发（推荐）"},
                         {"v": "mock", "t": "直投渲染（不改时间·不消耗额度）"}]},
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（基准日后 3 天）"},
                 {"v": "2", "t": "第 2 次（上次提醒后 7 天）"},
                 {"v": "3", "t": "第 3 次（上次提醒后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "触发", "v": "联网后打开 XHide/Vault"},
            {"k": "节点", "v": "第 1 次 基准日后 3 天；第 2·3 次 上次提醒后 7·30 天"},
            {"k": "额度", "v": "总共 3 次 · 用完提示重置手机"},
            {"k": "重试", "v": "当日满额逐日顺延，其它未放行最多试 3 天"},
        ],
    },
    {
        "id": "anti_peek_notice",
        "title": "建议开启防窥通知",
        "tag": "privacy · notification · 防偷窥 · anti-peek",
        "desc": "在原子化模拟器的测试环境中验证桌面智慧建议。手机联网，"
                "两项防窥开关关闭时，从当地工作日 08:00–12:00 的首次解锁触发。"
                "后续优先按首次后 7 天和 30 天验证。部分固件在第 3 次会按第 2 次"
                "重新计算 30 天，频控拦截时会补试。缺少前序记录时先验证前序，"
                "并点击让前一张卡消失。遇周末顺延到工作日。",
        "module": scenario_anti_peek_notice,
        "group": "隐私合规",
        "icon": "shield",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_anti_peek_notice.CARD_KEYWORDS,
        "params": [
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（首次）"},
                 {"v": "2", "t": "第 2 次（首次后 7 天）"},
                 {"v": "3", "t": "第 3 次（首次后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "第几次触发", "from": "trigger_no"},
            {"k": "解锁窗口", "v": "工作日 08:00–12:00"},
            {"k": "频控", "v": "首次 · 首次后 7 天 · 首次后 30 天"},
        ],
    },
    {
        "id": "personal_knowledge",
        "title": "个人知识库授权卡片",
        "tag": "privacy · knowledge · card",
        "desc": "蓝色底图的个人知识库服务授权卡片（TPK serviceId=66071 / "
                "规则 10061）。①DemoHost 调试功能下发云端配置；②设置/系统/"
                "增强服务/个人知识库服务关闭（必须点确认弹层）；③把时间拨到"
                "关闭后第 1/4/6/36/72/108 天的 12:35，息屏亮屏解锁出卡。"
                "卡片是自绘 View（控件树无文字），用蓝色像素占比 + 派发日志判定。",
        "module": scenario_personal_knowledge,
        "group": "隐私合规",
        "icon": "spark",
        "retryable": False,
        "params": [
            # 「第几次触发」= ability 15 的「总共最多 6 次」额度消耗到第几个。
            # 6 个节点日各对应一次额度，选 N 就只拨到第 N 个节点日去验：
            #   1→D+1、2→D+4、3→D+6、4→D+36、5→D+72、6→D+108。
            # 选「自动」= 把 6 次额度全跑一遍（原来 days 留空的行为）。
            {"key": "trigger_no", "type": "select", "label": "第几次触发",
             "value": "0",
             "options": [
                 {"v": "1", "t": "第 1 次（关闭后 D+1）"},
                 {"v": "2", "t": "第 2 次（关闭后 D+4）"},
                 {"v": "3", "t": "第 3 次（关闭后 D+6）"},
                 {"v": "4", "t": "第 4 次（关闭后 D+36）"},
                 {"v": "5", "t": "第 5 次（关闭后 D+72）"},
                 {"v": "6", "t": "第 6 次（关闭后 D+108）"},
                 {"v": "0", "t": "自动（6 次全跑）"},
             ]},
            {"key": "days", "type": "text", "label": "节点日（填了覆盖上面）",
             "value": "",
             "placeholder": "留空=按「第几次」；或 1,4,6,36,72,108"},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 12, "m": 35},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 8, "min": 3, "max": 60, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 8, "min": 3, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "10061 · 蓝色授权卡"},
            {"k": "第几次", "v": "1→D+1 · 2→D+4 · 3→D+6 · 4→D+36 · 5→D+72 · 6→D+108",
             "from": "trigger_no"},
            {"k": "节点日", "from": "days"},
            {"k": "额度", "v": "总共 6 次 · 每天 1 次"},
        ],
    },
    {
        "id": "worship_mode",
        "title": "开启礼拜模式卡片",
        "tag": "worship · prayer · BD · card",
        "desc": "青绿色清真寺底图的「启用礼拜模式」卡片（规则 10098 · "
                "intent AITIPS_Worship_Mode）。①OOBE 国家必须是孟加拉 BD"
                "（ability 29）；②设置/声音与振动/礼拜模式必须关闭"
                "（ability 59）；③时钟 App 里打开穆斯林时钟并授予定位权限；"
                "④把系统时间拨到所选礼拜前 15~30 分钟，息屏亮屏解锁出卡。"
                "频控：总共 3 次 / 30 天 2 次 / 间隔 7 天，正式环境只有恢复出厂才重置"
                "——所以前端用「第几次触发」直接选：第 1 次=当天、第 2 次=顺延 8 "
                "天（过 7 天间隔）、第 3 次=顺延 38 天（过 30 天 2 次），"
                "选「自动」则按 1→2→3 依次试（被 ability 21/43 拦下会自动换下一"
                "个候选日期，最多试 3 次）。"
                "「礼拜时段」可选自动/晨礼/晌礼/晡礼/昏礼/宵礼，自动=当天最早"
                "一个减掉提前量后仍落在 10:00~23:59 的礼拜。"
                "TACS 侧两张表（意图定义 / TPK 服务 18808）会被云端清单整表替换"
                "删掉，缺了就 filter by intentDefinition 或 filter by service "
                "not found 直接丢弃、永不出卡——场景已内置自愈：断网后"
                " pm clear com.transsion.atomiccore，TACS 重启即从 APK assets"
                " 整表重建（实测服务数 133 → 156、18808 回归），联网重建会被云端"
                "同步再删掉，所以这一步必须先断网，无需手动处理。",
        "module": scenario_worship_mode,
        "group": "礼拜模式",
        "icon": "moon",
        "retryable": False,
        # 声明关键词 → main._confirm_fn 会走「识别 + 抠图入库」这条链路。
        # 场景里已经用 card_probe 认出卡片并放进 r.pre_hit，_confirm_fn 看到
        # pre_hit 就直接抠图，不再回桌面重扫 90 秒（重扫会把轮播划走）。
        "card_keywords": scenario_worship_mode.CARD_KEYWORDS,
        "params": [
            # 「第几次触发」直接对应频控三条：1=当天，2=+8 天（过 ability 21
            # 的 7 天间隔），3=+38 天（过 ability 43 的 30 天 2 次）。
            # 设备当天已经触发过一次时，选 1 必然被 21 拦下——这就是用户
            # 反馈的「第二次点一键运行还是拨当天时间」的根治办法。
            {"key": "trigger_no", "type": "select", "label": "第几次触发",
             "value": "0",
             "options": [
                 {"v": "1", "t": "第 1 次（当天）"},
                 {"v": "2", "t": "第 2 次（顺延 8 天）"},
                 {"v": "3", "t": "第 3 次（顺延 38 天）"},
                 {"v": "0", "t": "自动（依次试 1/2/3）"},
             ]},
            # 五次礼拜：选中就拨到「该礼拜前 lead_min 分钟」
            {"key": "prayer", "type": "select", "label": "礼拜时段",
             "value": "auto",
             "options": [
                 {"v": "auto", "t": "自动（当天最早可用）"},
                 {"v": "fajr", "t": "晨礼 Fajr"},
                 {"v": "dhuhr", "t": "晌礼 Dhuhr"},
                 {"v": "asr", "t": "晡礼 Asr"},
                 {"v": "maghrib", "t": "昏礼 Maghrib"},
                 {"v": "isha", "t": "宵礼 Isha"},
             ]},
            {"key": "lead_min", "type": "number", "label": "提前量",
             "value": 18, "min": 15, "max": 30, "unit": "分钟（礼拜前 15~30）"},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 6, "min": 3, "max": 60, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 10, "min": 3, "max": 90, "unit": "秒"},
            # 1 = pm clear atomicbrain 清掉三条频控计数并重新拉起引擎。
            # 只用于测试环境；正式环境只有恢复出厂才该重置。
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 0, "min": 0, "max": 1, "unit": "（1=清计数并重启引擎）"},
        ],
        "specs": [
            {"k": "规则", "v": "10098 · 孟加拉礼拜模式"},
            {"k": "国家", "v": "OOBE 必须选孟加拉（BD）"},
            {"k": "额度", "v": "总共 3 次 · 30 天 2 次 · 间隔 7 天"},
            {"k": "第几次", "v": "1=当天 · 2=+8 天 · 3=+38 天 · 自动=依次试",
             "from": "trigger_no"},
            {"k": "礼拜", "v": "自动 / 晨礼 / 晌礼 / 晡礼 / 昏礼 / 宵礼",
             "from": "prayer"},
        ],
    },
    {
        "id": "battery",
        "title": "电量提醒卡片",
        "tag": "battery · low power · card",
        "desc": "白色圆角电量卡（intent transsion.intent.buddy.BATTERY_REMINDER）。"
                "①电量从 >10% 掉到 ≤10%（adb dumpsys battery set level 模拟）；"
                "②手机未进入省电模式（low_power=0）→ AI Suggestions 轮播出现电量卡"
                "（剩余时间 + 省电模式按钮）。每次都派发（syncBatteryReminder），可靠，"
                "常排在轮播后面需竖滑找白卡。",
        "module": scenario_battery,
        "group": "电量管理",
        "icon": "battery",
        "retryable": False,
        # 电量卡以图像渲染（无文字 rid），触发成功靠「派发 + 白卡可见」判定；
        # 不设 card_keywords 避免 _confirm_fn 走 90 秒文字重扫（图像卡扫不到）。
        "params": [
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 20, "min": 5, "max": 120, "unit": "秒"},
        ],
        "specs": [
            {"k": "触发", "v": "电量 >10% → ≤10% 且未进省电模式"},
            {"k": "意图", "v": "buddy.BATTERY_REMINDER"},
            {"k": "可靠性", "v": "每次都派发 · 滑轮播找白卡"},
        ],
    },
    {
        "id": "storage_saving_img",
        "title": "图片省存储卡片",
        "tag": "phonemaster · storage · low storage · img compress",
        "desc": "PhoneMaster 低存储建议卡（intent transsion.intent.aitips.AITIPS_STORAGE，"
                "serviceId 00211，卡名 Aitips_Storage）。按可用空间分三档："
                "A 剩余≥50%、B 20%~50%、C <20%。B/C 看可压缩量阈值（256G 机 B 5GB / C 3GB，"
                "7/3 天频控）；A 档不比压缩阈值，要求图片总量≥标称容量 10%（或视频≥10%，"
                "先图片后视频）。场景会先堆够图片素材（占标称容量约 11%，先清残留母本）"
                "再用 /data/local/tmp 的 1G 填充块把剩余空间调到目标档位，然后"
                "「改时间到 10 点后 → 进 Phone Master → 等远端低存储配置 → 回桌面 → "
                "灭屏等低存储扫描 → 解锁回桌面」，且必须匹配本轮 logcat 的 "
                "sendAtomicCoreData 派发证据，避免把轮播旧卡当成功；卡面标题为「图片压缩」。",
        "module": scenario_storage_saving,
        "group": "存储清理",
        "icon": "battery",
        "retryable": False,
        # 只放图片卡的词：视频压缩卡同链路、会一直挂在轮播里，混进来就会把
        # 上一轮留下的视频卡认成本场景成功（实测踩过）
        "card_keywords": ("图片压缩", "Compress Images", "ضغط الصور"),
        "params": [
            # inline=True：这一项贴在卡片上的运行按钮上方，像「第几次触发」那样
            # 一眼能改（这张卡没有有意义的触发次数，档位才是要先选的那一项）。
            {"key": "band", "type": "select", "label": "存储档位", "value": "C",
             "inline": True,
             "options": [
                 {"v": "A", "t": "A · 剩余 >50%"},
                 {"v": "B", "t": "B · 剩余 20%~50%"},
                 {"v": "C", "t": "C · 剩余 <20%"},
             ]},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
            {"key": "scan_sec", "type": "number", "label": "等扫描超时",
             "value": 300, "min": 30, "max": 600, "unit": "秒"},
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 1, "min": 0, "max": 1, "unit": "（1=pm clear PhoneMaster）"},
        ],
        "specs": [
            {"k": "触发", "v": "可用<20% / 20%~50% / >50% 三档"},
            {"k": "意图", "v": "aitips.AITIPS_STORAGE · 00211"},
            {"k": "卡面", "v": "图片压缩 3.13 GB · 18.26 GB/128 GB"},
            {"k": "闸门", "v": "B/C: 可压缩量≥2/3/5/8G 或 1/2/3/5G（7/3天频控）· A: 图片总量≥10%标称容量（先图后视频）"},
            {"k": "档位", "from": "band"},
            {"k": "息屏", "from": "scan_sec", "suffix": "s"},
        ],
    },
    {
        "id": "storage_saving_video",
        "title": "视频省存储卡片",
        "tag": "phonemaster · storage · low storage · video compress",
        "desc": "和图片省存储卡走同一条 PhoneMaster 低存储链路（intent "
                "transsion.intent.aitips.AITIPS_STORAGE，serviceId 00211），发卡时 "
                "type 取 «24»（视频）。B/C 看视频可压缩量阈值（256G 机 B 5GB / C 3GB，"
                "7/3 天频控），A 档不比阈值而要求视频总量≥标称容量 10%。场景会先清掉"
                "图片场景自造的竞争素材（图片分支优先，图片过线会先发图片卡），再用 ffmpeg "
                "并行造真实可解码的 1280x720@40M mp4（单条约 1.05G，按目标条数补齐）推到"
                "自建目录并入库 MediaStore，再用 /data/local/tmp 的 1G 填充块把剩余空间调到"
                "目标档位，然后「改时间到 10 点后 → 进 Phone Master → 等远端低存储配置 → "
                "回桌面 → 灭屏等扫描 → 解锁回桌面」，必须匹配本轮 sendAtomicCoreData 与"
                "「视频压缩」卡面的派发证据（避免旧轮播卡误判）；卡面标题为「视频压缩」。",
        "module": scenario_storage_saving_video,
        "group": "存储清理",
        "icon": "video",
        "retryable": False,
        "card_keywords": (
            "视频压缩", "Video Compression", "ضغط الفيديو",
        ),
        "params": [
            {"key": "band", "type": "select", "label": "存储档位", "value": "B",
             "inline": True,
             "options": [
                 {"v": "A", "t": "A · 剩余 >50%"},
                 {"v": "B", "t": "B · 剩余 20%~50%"},
                 {"v": "C", "t": "C · 剩余 <20%"},
             ]},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
            {"key": "scan_sec", "type": "number", "label": "等扫描超时",
             "value": 300, "min": 30, "max": 600, "unit": "秒"},
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 1, "min": 0, "max": 1, "unit": "（1=pm clear PhoneMaster）"},
        ],
        "specs": [
            {"k": "触发", "v": "可用<20% / 20%~50% / >50% 三档"},
            {"k": "意图", "v": "aitips.AITIPS_STORAGE · 00211"},
            {"k": "卡面", "v": "视频压缩 8.41 GB · 90.25 GB/256 GB"},
            {"k": "闸门", "v": "B/C: 视频可压缩量≥2/3/5/8G 或 1/2/3/5G（7/3天频控）· A: 视频总量≥10%标称容量（图片优先）"},
            {"k": "档位", "from": "band"},
            {"k": "息屏", "from": "scan_sec", "suffix": "s"},
        ],
    },
]


def _wire_freq_params() -> None:
    """给带频控的卡片补上「第几次触发」「没出卡时」两个参数。

    为什么不在每张卡的注册表里手写：带频控的卡有二十多张（重要日 8 张 +
    生活卡 + 闹钟/火车/路况/快递/航班/礼拜……），手写一份就有一份漏的风险，
    而「哪些卡有频控」这件事 freq_control.SCENARIO_FREQ 已经是唯一事实源。
    这里按它统一注入：登记过的场景一定有这两个参数，没登记的不注入（避免
    给「每次都派发」的卡加一个没意义的次数选择）。

    参数顺序也统一：插在 params 最前面 —— 用户最先要回答的就是「测第几次」，
    排在「找卡超时」这类细项前面更符合点开的顺序。

    例外：有的卡「测第几次」没有意义（频控在 App 自己的 sp 里、场景每次都会清掉），
    它们会在注入之后把 trigger_no 从参数表里摘掉，改由卡面上的 inline 参数顶上来，
    见下面 storage_saving_img 那一段。摘掉的只是展示，_allowed_params 仍放行这两个键。
    """
    for sce in SCENARIOS:
        sid = str(sce.get("id") or "")
        if sid == "smart_traffic" or freq_control.freq_of(sid) is None:
            continue
        params = list(sce.get("params") or [])
        keys = {str(p.get("key") or "") for p in params}
        extra: list[dict] = []
        if TRIGGER_NO_PARAM["key"] not in keys:
            extra.append(dict(TRIGGER_NO_PARAM))
        if AUTO_RETRY_PARAM["key"] not in keys:
            extra.append(dict(AUTO_RETRY_PARAM))
        if extra:
            sce["params"] = extra + params


# 出行&快递服务按用户实际使用顺序排列：航班主卡 → 航班附属卡 → 火车主卡 →
# 火车附属卡 → 快递/其它服务。其余分组保持原注册顺序。
_TRAVEL_ORDER = {
    "flight_reminder": 10,
    "airport_security": 30,
    "baggage_carousel": 40,
    "transfer_ride": 50,
    "train_first_show": 60,
    "train_change": 70,
    "train_transfer_ride": 80,
    "train_gate_change": 90,
    "train_gate": 100,
    "courier_parcel": 110,
}
_scenario_order = {id(s): i for i, s in enumerate(SCENARIOS)}
_group_order = {}
for _s in SCENARIOS:
    _group_order.setdefault(_s.get("group") or "", _scenario_order[id(_s)])
SCENARIOS.sort(key=lambda s: (
    _group_order.get(s.get("group") or "", _scenario_order[id(s)]),
    (_TRAVEL_ORDER.get(s.get("id"), 999999)
     if s.get("group") == "出行&快递服务"
     else _group_order.get(s.get("group") or "", _scenario_order[id(s)])),
    _scenario_order[id(s)],
))

_wire_freq_params()
# Visha 固定自动检测频控，不向前端展示日期或重试选项。
_visha_params = next((s.get("params") for s in SCENARIOS
                      if s.get("id") == "visha_music_suggest"), None)
if _visha_params is not None:
    _visha_params[:] = [p for p in _visha_params
                        if p.get("key") not in ("trigger_no", "auto_retry")]
_audiobook_sce = next(s for s in SCENARIOS if s["id"] == "ximalaya_audiobook_widget")
_audiobook_sce["no_cache_clear"] = True
_audiobook_sce["params"] = [p for p in _audiobook_sce["params"]
                          if p.get("key") not in ("trigger_no", "auto_retry")]
_audiobook_sce["desc"] = "优先保留已显示的听书卡；自动补足使用时长，仅频控拦截时顺延时间。"
_audiobook_sce["specs"] = [
    {"k": "门槛", "v": "近 7 天前台累计超过 30 分钟"},
    {"k": "频控", "v": "当前固件每天 2 次，间隔至少 2 小时"},
    {"k": "卡面", "v": "未登录显示发现专辑；登录订阅后显示听书封面"},
]
_COMMUTE_SCENARIOS = frozenset(("navi_amap_widget", "navi_tencent_widget", "navi_baidu_widget"))
_MEDIA_SCENARIOS = frozenset(("qqmusic_played_widget", "music_recent_widget", "video_recent_widget"))
_RULE_CONTROLLED_SCENARIOS = _COMMUTE_SCENARIOS | _MEDIA_SCENARIOS | {"ximalaya_audiobook_widget"}
for _life_sce in SCENARIOS:
    if (_life_sce.get("module") is scenario_life_card
            and _life_sce.get("hidden", {}).get("card") in scenario_life_card.PROD_CLOUD_CARDS):
        _life_sce["specs"].append({"k": "云环境", "v": "一键运行自动切换并检查正式环境"})
for _commute_sce in SCENARIOS:
    if _commute_sce["id"] not in _COMMUTE_SCENARIOS:
        continue
    _commute_sce["no_cache_clear"] = True
    _commute_sce["params"] = [p for p in _commute_sce["params"]
                              if p.get("key") not in ("trigger_no", "auto_retry")]
    _commute_sce["specs"].append({"k": "频控", "v": "当前固件每天 2 次，间隔 2 小时；满额跳下个工作日"})
for _media_sce in SCENARIOS:
    if _media_sce["id"] not in _MEDIA_SCENARIOS:
        continue
    _media_sce["no_cache_clear"] = True
    _media_sce["params"] = [p for p in _media_sce["params"]
                            if p.get("key") not in ("trigger_no", "auto_retry")]
    _media_sce["specs"].append({"k": "自动频控", "v":
        "每天 2 次；复查确认无卡且当天满额后才顺延到次日" if _media_sce["id"] == "qqmusic_played_widget"
        else "每天 2 次、间隔 2 小时；仅 10:00–22:00，满额切下一天 10:00"})
# 火车短信入口统一使用 SmsMock 的 UTF-8 脚本写入方式。
for _train_sce in SCENARIOS:
    if not _train_sce["id"].startswith("train_"):
        continue
    _train_params = _train_sce["params"]
    _train_keys = {p["key"] for p in _train_params}
    for _train_param in (
        {"key": "train_no", "type": "text", "label": "原车次" if _train_sce["id"] == "train_change" else "车次", "value": ""},
        {"key": "train_station", "type": "text", "label": "出发站", "value": ""},
        {"key": "dep_city", "type": "text", "label": "出发地", "value": ""},
        {"key": "arr_city", "type": "text", "label": "目的地", "value": ""},
        {"key": "travel_date", "type": "text", "label": "出发日期（留空当天）", "value": ""},
    ):
        if _train_param["key"] not in _train_keys:
            _train_params.append(_train_param)
    for _train_param in _train_params:
        if _train_param["key"] == "mode":
            for _option in _train_param["options"]:
                if _option["v"] == "real" and _train_sce["id"] != "train_gate_change":
                    _option["t"] = "短信模拟写入（推荐）"
        if _train_param["key"] == "wait_sec":
            _train_param.update(value=120, min=60)
    if _train_sce["id"] == "train_change":
        _train_params.append({"key": "changed_train_no", "type": "text", "label": "改签车次", "value": ""})
        _train_sce["desc"] = "自动查询同站的两趟车次。先写入原车次购票短信并确认出卡，再写入另一车次的改签短信；保留两趟行程，在原车次发车后一分钟检查改签卡。"
        _train_sce["specs"] = [{"k": "短信", "v": "SmsMock UTF-8 写入"}, {"k": "改签", "v": "新增第二趟行程"}, {"k": "设备", "v": "root"}]
    elif _train_sce["id"] == "train_first_show":
        _train_sce["desc"] = "每台手机每天最多下发 2 次。写入 12306 购票短信，调到发车前 3 小时触发。满额后自动顺延到次日重试。"
        _train_sce["specs"] = [{"k": "频控", "v": "每天最多 2 次"}, {"k": "触发", "v": "发车前 3 小时"}, {"k": "设备", "v": "root"}]
    elif _train_sce["id"] == "train_transfer_ride":
        _train_sce["desc"] = ("按 SmsMock 方法写入购票短信并确认出行卡，再调到发车前90分钟触发接驳卡。"
                              "接驳卡还要过一道 App 门：滴滴/支付宝都没装时 "
                              "TrainChinaUtils 打 transferRide:skip no didi/alipay 直接返回，"
                              "所以真实链路会在两个都没装时自动装滴滴（76MB 单 APK）。")
        _train_sce["specs"] = [{"k": "短信", "v": "SmsMock UTF-8 写入"}, {"k": "触发", "v": "发车前90分钟"},
                               {"k": "App", "v": "没装滴滴就自动装（支付宝 388MB 不做默认）"},
                               {"k": "设备", "v": "root"}]
for _sms_sce in SCENARIOS:
    if _sms_sce["id"].startswith("train_") or _sms_sce["id"] in ("flight_reminder", "baggage_carousel"):
        _sms_sce["params"] = [p for p in _sms_sce["params"]
                              if p["key"] not in ("trigger_no", "auto_retry", "day_offset")]
# 图片省存储卡的频控在 PhoneMaster 自己的 sp 里（同档 3 天 / 换档 7 天 /
# noClickCount>=3 时 2 天），和「第几次触发」的那套设备日期顺延完全无关 ——
# 场景默认 pm clear PhoneMaster 已经把频控整体复位了。所以「第几次触发」从参数里
# 摘掉，让「存储档位」（inline=True）成为卡片上方那一行、也是唯一要先选的一项。
# 「没出卡时」（auto_retry）留着：这张卡本来就慢且偶尔被同屏的天气卡挤掉，
# 要不要自动重试值得让人自己决定。只摘前端展示：_allowed_params 照样放行
# trigger_no，老前端/脚本显式传它也不会报错。
for _ss_sce in SCENARIOS:
    if _ss_sce["id"] in ("storage_saving_img", "storage_saving_video"):
        _ss_sce["params"] = [p for p in _ss_sce["params"] if p["key"] != "trigger_no"]
SCENARIOS_BY_ID = {s["id"]: s for s in SCENARIOS}

# 卡片运行在哪个「云环境」——目录卡片上的小字标注用（正式环境 / 测试环境 / 跟随设备）：
#   test  = 场景自己会切到测试云 / 勾选 rb_test 再跑（公告 17.1、防偷窥等）
#   follow= 按设备当前云环境（getCloudEnv）决定出真数据还是模拟（出行类）
#   prod  = 不碰云环境、默认正式（其余全部）
# 事实来源见各场景模块里的 prepare_test_cloud / uses_test_cloud / rb_prod。
_ENV_TEST_IDS = frozenset({
    # 17.1 公告 7 张（scenario_notice_171 / scenario_power_outage_171 校验 rb_test）
    "power_outage_warning_171", "power_outage_warning_171_24",
    "power_outage_restore_171", "traffic_warning_171", "traffic_restore_171",
    "water_outage_warning_171", "water_outage_restore_171",
    # 其余自动切测试云的场景
    "anti_peek_notice", "personal_knowledge",
})
# 出行场景已统一改为自动切到正式云环境运行，不再跟随设备当前环境。


def _scenario_env(s: dict) -> str:
    """场景卡片的云环境标注值：prod / test / follow。"""
    if s.get("env"):
        return s["env"]
    sid = s["id"]
    if sid in _ENV_TEST_IDS:
        return "test"
    return "prod"


# 已确认存在的常见位置；找不到就在 SEARCH_ROOTS 下按 scrcpy*/scrcpy.exe 扫一层。
SCRPCY_CANDIDATES = [
    r"D:\APPS\scrcpy-win64-v3.3.3\scrcpy.exe",
    r"D:\tools\scrcpy\scrcpy.exe",
    r"C:\tools\scrcpy\scrcpy.exe",
    r"D:\scrcpy\scrcpy.exe",
    r"C:\scrcpy\scrcpy.exe",
]
SCRPCY_SEARCH_ROOTS = ["D:\\APPS", "D:\\tools", "C:\\tools", "D:\\", "C:\\Program Files"]
