"""手机遥控台入口：python main.py

启动后自动打开浏览器（零配置），页面上点「一键运行」即可自动操控手机。
只绑定 127.0.0.1 —— 绑 0.0.0.0 会让同局域网任何人控制插着的手机，绝不能那么做。

可选参数：
    python main.py              默认 127.0.0.1:8765 并自动开浏览器
    python main.py --port 9000  换端口
    python main.py --no-open    不自动开浏览器
"""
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
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import card_art_worker

# 打包后用同一个 exe 启动裁切进程，避免初始化服务、设备和更新逻辑。
if __name__ == "__main__" and sys.argv[1:2] == ["--card-art-worker"]:
    card_art_worker.run()
    raise SystemExit(0)

import adbutils
import app_version
_START_VERSION = app_version.VERSION
import github_update
import updater
import app_log
import card_gallery
import run_history
import card_probe
import card_thumbs
import fast_clock
import freq_control
import locale_kit
import locale_switch
import runtime_paths
import scenario_alarm
import scenario_airport_security
import scenario_alarm_close
import scenario_alarm_prompt
import scenario_app_suggest
import scenario_transsion_work
import scenario_baggage_carousel
import scenario_birthday
import scenario_boomplay_music
import scenario_visha_music
import scenario_courier
import scenario_cross_region
import scenario_festival
import scenario_flight
import scenario_greeting
import scenario_life_card
import scenario_anti_peek_notice
import scenario_app_lock
import scenario_train_card
import scenario_power_outage
import scenario_power_outage_171
import scenario_power_outage_171_24
import scenario_power_outage_restore_171
import scenario_traffic_warning_171
import scenario_traffic_restore_171
import scenario_water_outage_warning_171
import scenario_water_outage_restore_171
import scenario_power_restore
import scenario_power_saving
import scenario_satellite
import scenario_smart_traffic
import scenario_storage_saving
import scenario_storage_saving_video
import scenario_abnormal_weather
import scenario_summary_report
import scenario_personal_knowledge
import scenario_dual_system
import scenario_worship_mode
import scenario_battery
import scenario_transfer_ride
import scenario_train_transfer
import scenario_train_gate
from phone_ctl import DailyQuotaFull
from phone_ctl import Device, UiError, ScenarioStopped

HOST = "127.0.0.1"
PORT = 8765
FALLBACK_PORT = 18765
_START_TIME = time.time()
SCENARIO_MAX_SEC = 40 * 60  # 看门狗：场景最长跑 40 分钟（闹钟卡需等 20 分钟出卡）
# 前端产物是只读资源：源码直跑时在工作目录，打包后在 exe 的解包目录里。
WEB = runtime_paths.resource_path("web")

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

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}

_lock = threading.Lock()
_emit_lock = threading.Lock()   # 事件写入专用锁：识别循环里频繁 emit 不应阻塞 /api/status

# ── 多设备并发：每台设备一个 Session ──────────────────────────────────
#
# 以前这里是一堆模块级单例（_state / _ctrl / _events / _confirm_state / _dev…），
# 天生只能跑一台设备：第二台只要一点运行就会撞上「已有任务在运行」。
# 现在按串号拆成 Session，一台设备一份上下文；场景侧一行都不用改 ——
# 场景拿到的 emit / control / confirm_fn / ask_fn 本来就是参数，它们从不 import main。
EVENT_LIMIT = 4000   # 每台设备最多留这么多条事件，跑久了自动滚掉最老的

_selected: str | None = None   # 前端「正在查看」的串号；失效后自动回落
# 上一次「看到过任何设备」的时刻：用来识别「设备刚还在、这一瞬列表空了」的
# transport 重注册窗口（插第二台时必然发生），见 _status 里的补采逻辑。
_last_devs_seen: float = 0.0
_model_cache: dict[str, str] = {}   # serial -> ro.product.model，读过就记住
# 下面四个都是 serial -> (时间戳, 结果)：多台设备各测各的，不能共用一份。
_country_cache: dict[str, tuple[float, dict]] = {}      # 国家检测，10 秒缓存
_root_cache: dict[str, tuple[float, dict]] = {}         # root 检测，10 秒缓存
_fans_cache: dict[str, tuple[float, dict]] = {}         # FANS 版检测，10 秒缓存
_model_info_cache: dict[str, tuple[float, dict]] = {}   # 型号检测，30 秒缓存
_caps_cache: dict[str, tuple[float, dict]] = {}         # 能力快照（给前端置灰用），60 秒
_caps_warming: set[str] = set()
_CAPS_TTL = 60.0

# /api/status 里每条 adb 探针的超时（秒）。状态轮询 3~5 秒一次，插两台时只要有一台
# transport 半死（拔线瞬间、授权弹窗挂着），默认 600 秒 socket 超时会让整页卡在
# 「正在重新检测设备…」。给个短超时，到点当「未知」返回，页面照常渲染。
_STATUS_PROBE_TIMEOUT = 3.0

# 读设备列表专用 client：adbutils 全局那个 `adb` 有两处不合用 ——
#   1) 它的 socket_timeout 是 None（等于阻塞无限），adb server 卡住时这个调用会挂死；
#   2) `device_list()` 会对每台设备单独往返一次 `get_state()`，而 `iter_device()`
#      里写死了 `if info.state != "device": continue` —— offline / unauthorized 的
#      设备被整条丢掉，状态接口里那条「状态异常（offline）」分支几乎走不到。
# `AdbClient.list()` 只发一次 `host:devices` 就把串号和状态一起拿回来（docstring
# 明写 including offline），既不逐台往返，也不会因为其中一台半死而整张表清空。
_ADB_CLIENT = adbutils.AdbClient(socket_timeout=_STATUS_PROBE_TIMEOUT)


class Session:
    """一台设备的独立运行上下文。原先「全进程唯一」的东西都搬到了这里。

    每台设备各自持有：设备句柄、事件流（含独立自增 id）、运行快照、上次结果、
    暂停/结束开关、卡片确认与前置询问的等待状态。这样两台设备可以同时跑同一张
    或不同的卡片，事件、进度、暂停、结束全都互不干扰。
    """

    __slots__ = ("serial", "dev", "events", "seq", "run", "prev_run", "ctrl",
                 "confirm_evt", "confirm_state", "ask_evt", "ask_state", "thread",
                 "locale_stash")

    def __init__(self, serial: str):
        self.serial = serial
        self.dev: Device | None = None
        self.events: list[dict] = []
        self.seq = 0
        self.run = {"running": False, "result": None, "error": None,
                    "scenario": None, "started_at": None, "finished_at": None}
        self.prev_run = {"id": None, "ok": False}
        self.ctrl = {"paused": False, "stop": False}
        self.confirm_evt = threading.Event()
        # reason / reason_text：自动识别失败时，为什么没出卡（见 freq_control
        # .classify_failure）。它是「先报原因、再自动切时间重试」的输入 ——
        # 没有它，前端只能报一句「没找到卡片」，用户不知道该重跑还是等下个月。
        self.confirm_state = {"pending": False, "ok": None,
                              "reason": "", "reason_text": ""}
        self.ask_evt = threading.Event()
        self.ask_state = {"pending": False, "ok": None, "prompt": ""}
        self.thread: threading.Thread | None = None
        # 触发语言快照：跑之前读到的系统语言。只有本轮真的切过语言才记，
        # 收尾时按它还原（取走即删，第二次返回 None —— 和停电三张卡的
        # _REGION_STASH 是同一套幂等写法）。
        self.locale_stash: dict | None = None

    # ---- 事件流：一台设备一条，id 用进程内全局递增 ----
    #
    # id 全局递增（不是每台各从 1 开始）：这样「不带 serial 拉全部事件」时
    # 几台设备的流合并起来仍然是一条严格递增的序列，一条游标就能同时跟住
    # 所有设备；而单台的事件 id 也必然递增，所以 ?serial= 的按台游标照样能用。
    def emit(self, e: dict) -> None:
        global _ev_seq
        with _emit_lock:
            e = dict(e)
            _ev_seq += 1
            self.seq = _ev_seq
            e["id"] = self.seq            # 全局递增，前端一条游标跟所有设备
            e["ts"] = round(time.time(), 3)
            e["serial"] = self.serial
            self.events.append(e)
            if len(self.events) > EVENT_LIMIT:
                del self.events[:len(self.events) - EVENT_LIMIT]
        # 锁外落盘：写文件慢不能挡住别台设备 emit（内存事件流才是前端的实时来源）。
        app_log.event(e)

    def log(self, msg: str, no: int = 0) -> None:
        self.emit({"t": "log", "no": no, "msg": msg})

    def events_after(self, after_id: int) -> list[dict]:
        with _emit_lock:
            return [dict(e) for e in self.events if e["id"] > after_id]

    def snapshot(self) -> dict:
        """给 /api/status、/api/events 用的运行快照。

        必须带 result：多机时前端「正在看的那台」用的就是这份快照（d.runs[serial]），
        不带 result 的话成功跑完的机器前端拿不到 confirmed_ok / summary，
        进度会永远停在 95%、结算动效也不会触发 —— 出卡的机器显示「未出卡」，
        没出卡的反而因为 error 字段有值能正常结算（木桶效应）。

        不用 _lock：snapshot 是纯读操作（Python dict 读在 GIL 下原子），
        用 _lock 会被场景执行线程长期持有导致 HTTP API 阻塞超时。"""
        return {"serial": self.serial,
                "running": bool(self.run["running"]),
                "paused": bool(self.ctrl["paused"]),
                "result": self.run["result"],
                "scenario": self.run["scenario"],
                "started_at": self.run["started_at"],
                "finished_at": self.run["finished_at"],
                "error": self.run["error"]}

    def full_run(self) -> dict:
        """不用 _lock（同 snapshot，纯读操作）。"""
        return {k: self.run[k] for k in
                ("running", "result", "error", "scenario",
                 "started_at", "finished_at")} | {"paused": self.ctrl["paused"],
                                                 "serial": self.serial}


_SESSIONS: dict[str, Session] = {}
_ev_seq = 0   # 全局事件序号：合并多台事件流时保证 id 唯一且递增


def _session(serial: str) -> Session:
    """按串号拿 Session（没有就建一个）。串号允许为空串（当前没有设备）。"""
    key = str(serial or "")
    # 纯读 + dict get/set 在 GIL 下原子，不用 _lock
    sess = _SESSIONS.get(key)
    if sess is None:
        sess = _SESSIONS[key] = Session(key)
    return sess


def _peek_session(serial: str) -> "Session | None":
    """只查不建：给「只想读状态」的地方用，避免凭空造出一条空会话。"""
    return _SESSIONS.get(str(serial or ""))


def _all_sessions() -> list["Session"]:
    # 纯读操作，不用 _lock（Python dict 读在 GIL 下原子）
    return list(_SESSIONS.values())


def _any_running() -> bool:
    """任意一台设备是否有场景在跑 —— adb 自愈敢不敢动手就看它。"""
    # 纯读操作，不用 _lock
    return any(s.run["running"] for s in _SESSIONS.values())


def _running_serials() -> list[str]:
    # 纯读操作，不用 _lock
    return [s.serial for s in _SESSIONS.values() if s.run["running"]]


def _resolve_serial(raw: object = None) -> str:
    """把请求里的 serial 解析成真实串号：显式给的 → 当前查看的 → 第一台在线的。"""
    s = str(raw or "").strip()
    if s:
        return s
    if _selected:
        return _selected
    for serial, st in _adb_devs():
        if st == "device":
            return serial
    return ""


def _serial_pending(kind: str) -> str:
    """哪台设备正在等前端答复（confirm / ask）。

    两台设备几乎同时跑到「卡片是否已触发」那一问时，前端如果没带串号，
    默认按 _selected 答就可能答到另一台身上 —— 先找真正在等的那台。
    """
    with _lock:
        for sess in _SESSIONS.values():
            st = sess.ask_state if kind == "ask" else sess.confirm_state
            if st["pending"]:
                return sess.serial
    return ""


def _caps_for(serial: str, dev) -> dict:
    """单台设备的「能跑哪些卡」快照：国家 / root / FANS / 型号。

    多设备下每台各自一份（老代码只有当前设备一份，切设备就得重测）。
    60 秒缓存；设备正在跑场景时只回旧值 —— 状态接口每 3~5 秒被拉一次，
    不能让 root/fans/modelInfo 那几条 adb shell 去打扰正在跑的场景。
    """
    now = time.time()
    hit = _caps_cache.get(serial)
    if hit and now - hit[0] < _CAPS_TTL:
        return hit[1]
    if hit is not None:
        sess = _session(serial)
        if sess.run["running"]:
            return hit[1]
    caps = {"country": _device_country(dev), "root": _device_root(dev),
            "fans": _device_fans(dev), "modelInfo": _device_model_info(dev)}
    _caps_cache[serial] = (now, caps)
    return caps


def _warm_caps_async(serials: list[str]) -> None:
    """后台把非当前设备的「能力快照」预热出来，别让 /api/status 被拖慢。

    每台机器要跑 4 组探测（其中 modelInfo 是 6 条 getprop），串行做完再返回
    会让状态接口在设备一多时明显变卡；前端只是用这些字段决定「一键运行」
    要不要置灰，晚一个轮询周期拿到完全无所谓。
    """
    todo: list[str] = []
    with _lock:
        for s in serials:
            if s and s not in _caps_warming and s not in _caps_cache:
                _caps_warming.add(s)
                todo.append(s)
    if not todo:
        return

    def _work() -> None:
        try:
            for s in todo:
                try:
                    sess = _session(s)
                    if sess.run["running"]:
                        continue
                    dev = get_device(s)
                    _caps_for(s, dev)
                except Exception:  # noqa: BLE001 —— 预热失败下一轮再来
                    continue
        finally:
            with _lock:
                for s in todo:
                    _caps_warming.discard(s)

    threading.Thread(target=_work, name="warm-caps", daemon=True).start()

# NOTE 系列机型：纪念日策划案卡片（anniversary）在这些机型上实测不出卡
# （轮播翻满一圈也找不到），前端据此把按钮置灰。
# 遇到新机型往这里加一行即可 —— 用白名单而不是正则，避免误伤其他机型。
NOTE_MODELS = (
    "X6766", "X6765", "X6878", "X6886", "X6833", "X6836",
)
_last_adb_chase = 0.0   # 最近一次 adb 自愈尝试的时间戳（节流用）
# 启动时解析出的 adb 绝对路径。打包后 PATH 里没有 adb，只有资源目录里那份；
# 源码直跑时通常解析到系统安装的 adb。解析不到就退回裸 "adb" 交给 PATH。
_ADB: str | None = runtime_paths.bootstrap()
_SCRCPY_UNSET = object()
_scrcpy: object = _SCRCPY_UNSET   # 未解析哨兵；解析后缓存 str | None


def _find_scrcpy() -> str | None:
    """定位 scrcpy.exe。结果缓存，避免每 5 秒的 /api/status 反复扫盘。

    顺序：SCRCPY_PATH 环境变量 -> PATH -> 已知候选 -> 常见目录下扫一层。
    """
    global _scrcpy
    if _scrcpy is not _SCRCPY_UNSET:
        return _scrcpy  # type: ignore[return-value]
    found = os.environ.get("SCRCPY_PATH") or shutil.which("scrcpy")
    if not found:
        # 打包后 scrcpy 若一起塞进了资源目录，优先用那份（不依赖用户装在哪）
        for cand in (runtime_paths.resource_path("scrcpy", "scrcpy.exe"),
                     runtime_paths.resource_path("scrcpy.exe")):
            if cand.is_file():
                found = str(cand)
                break
    if not found:
        for cand in SCRPCY_CANDIDATES:
            if Path(cand).is_file():
                found = cand
                break
    if not found:
        for root in SCRPCY_SEARCH_ROOTS:
            r = Path(root)
            if not r.is_dir():
                continue
            hits = sorted(r.glob("*/scrcpy.exe")) + sorted(r.glob("scrcpy*/scrcpy.exe"))
            if hits:
                found = str(hits[0])
                break
    _scrcpy = found or None
    return _scrcpy  # type: ignore[return-value]


def _probe_shell(dev, cmd: str, timeout: float = 8.0) -> str:
    """状态接口用的探针命令：优先走带超时、不重试的通道，返回去空白的字符串。

    为什么需要它：`Device.shell()` 走 `_call()`，遇到传输层抖动会重试三次、每次
    还等 `_wait_transport(20s)`；底层 socket 超时又是 adbutils 的默认 600 秒。
    状态轮询每 3~5 秒就要问一遍国家/root/FANS，插两台时只要有一台的 transport
    半死（拔线瞬间、授权弹窗挂在那儿），页面就会一直停在「正在重新检测设备…」。
    `Device.shell_timeout()` 不重试、超时返回 None，正是为这种探针场景准备的。

    拿不到就返回空串：三个调用方的判据都是「空 = 未知」，未知不拦用户。
    """
    fn = getattr(dev, "shell_timeout", None)
    if fn is not None:
        try:
            return (fn(cmd, timeout=timeout) or "").strip()
        except Exception:  # noqa: BLE001 —— 非超时的异常也当成「没读到」
            return ""
    return (dev.shell(cmd) or "").strip()


def _device_country(dev) -> dict:
    """读设备 OOBE 国家，判断是否为中国 / 孟加拉。结果给前端做「一键运行」置灰依据。

    为什么需要它：节日祝福卡片（`festival_*`）依赖 OOBE 国家=中国才会触发，
    礼拜模式卡片（`worship_mode`）依赖 OOBE 国家=孟加拉（规则 10098 里
    `ability 29 CountryArea CONTAIN ["BD"]`）才会触发。以前是场景跑到一半弹
    一个「是否已在 OOBE 里把国家调整到中国？」让人点。现在改成开跑前就自动
    检测，前端把按钮置灰并写明原因，用户点不了也就不会白等两分钟再失败。

    判据（实测 X6766 / LK7k）：
      * `persist.tr_oobe.country`  —— 主判据，XOS 在 OOBE 里写入的就是它；
      * `persist.sys.locale` 的 `-CN` 后缀 —— 兜底（部分机型只改语言）。
    两个都读不到时返回 unknown，前端**不**据此置灰（宁可放行也别误拦）。
    `is_bd` 只看 OOBE 国家（locale 的 `-BD` 只是语言区域，不能当国家用），
    读不到同样是 None = 放行。

    每次 /api/status 都调，但 adb 往返一次约 80ms，且带 10 秒缓存，
    对 3~5 秒一次的状态轮询没有压力。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _country_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"country": "", "is_cn": None, "is_bd": None, "source": ""}
    try:
        raw = _probe_shell(dev, "getprop persist.tr_oobe.country")
        if raw:
            out.update(country=raw, is_cn=(raw.upper() == "CN"),
                       is_bd=(raw.upper() == "BD"), source="oobe")
        else:
            loc = _probe_shell(dev, "getprop persist.sys.locale")
            out["country"] = loc
            if loc:
                out.update(is_cn=loc.upper().endswith("-CN"), source="locale")
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _country_cache[serial] = (now, out)
    return out


_MODEL_PROPS = (
    "ro.product.odm.model",      # Infinix X6765  ← 最像人读的
    "ro.product.vendor.model",   # Infinix X6765
    "ro.product.device",         # Infinix-X6765
    "ro.build.product",          # Infinix-X6765
    "ro.product.name",           # X6765-OP
    "ro.product.model",          # XYZ / XXX —— 厂商占位名，基本不可用
)
_MODEL_PLACEHOLDERS = frozenset({"xyz", "xxx", "unknown", "null", "none", "android"})


def _read_props(serial: str, timeout: float = 8.0) -> dict[str, str]:
    """一次 adb 往返读回全部系统属性（getprop 不带参数）。

    逐个 prop.get(key) 六次往返要 0.4 秒上下，而 /api/status 是每 3~5 秒
    被拉一次的接口，多机时这点延迟会叠加成「设备识别不出来」。

    **必须给 timeout**：adbutils 的默认 socket 超时是 600 秒，插两台时只要
    某台的 transport 半死（拔线瞬间、调试授权弹窗挂在那儿），这条 getprop
    能把整个 /api/status 拖到十分钟不返回 —— 前端没有请求超时，页面就会
    一直停在「正在重新检测设备…」。超时就抛 AdbTimeout，由调用方降级成
    「型号读不到、退回串号」。
    """
    raw = adbutils.adb.device(serial=serial).shell("getprop", timeout=timeout) or ""
    out: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("[") or "]: [" not in line:
            continue
        key, _, rest = line[1:].partition("]: [")
        out[key.strip()] = rest.rstrip("]").strip()
    return out


def _pretty_model(value: str) -> str:
    """Infinix-X6765 → Infinix X6765（只在本段是纯字母品牌名时才动）。"""
    value = (value or "").strip()
    if not value or " " in value or "-" not in value:
        return value
    head = value.split("-", 1)[0]
    if len(head) >= 3 and head.isalpha():
        return value.replace("-", " ")
    return value


def _device_model(serial: str) -> str:
    """机型显示名（如 Infinix X6765）。串号是内部编号，界面上给用户看机型更直观。

    为什么不能只读 ro.product.model：实测传音/Infinix 机上它是厂商占位名
    （X6765 上 ro.product.model = XYZ、ro.product.marketname = XXX），于是
    **所有**同品牌机器都叫 XYZ —— 同一个型号插两台，前端的设备胶囊和多机
    浮层就渲染出两个一模一样的名字，看着像「识别不到」。真正的型号藏在别的
    属性里，按 _MODEL_PROPS 的顺序逐个降级，取第一个不是占位名的。

    只读一次就缓存：同一台机器的属性不会变，而 /api/status 每 5 秒被拉一次，
    每次都去问 adb 纯属浪费往返。
    """
    if serial in _model_cache:
        return _model_cache[serial]
    name = ""
    try:
        props = _read_props(serial)
        for key in _MODEL_PROPS:
            val = (props.get(key) or "").strip()
            if val and val.lower() not in _MODEL_PLACEHOLDERS:
                name = val
                break
    except Exception:  # noqa: BLE001 —— 读不到就留空，前端退回串号
        name = ""
    name = _pretty_model(name)
    if name:
        _model_cache[serial] = name
    return name


def _device_label(model: str, serial: str, dup: bool) -> str:
    """设备在界面上的唯一名字。

    dup = 这一批里还有别的设备和它同机型（同型号插两台、或属性全都读不到），
    这时必须带上串号尾段，否则两个胶囊/两行浮层长得一模一样，用户分不清。
    """
    base = (model or "").strip()
    tail = serial[-4:] if len(serial) > 4 else serial
    if not base:
        return f"设备 · {tail}"
    return f"{base} · {tail}" if dup else base


def _err_name(serial: str) -> str:
    """报错文案里的设备名：`机型 · 尾4位`，读不到机型就只给尾4位。

    为什么不在报错路径上现读一次型号：报错往往正是设备半死的时候，再去
    getprop 一次只会把「设备异常」变成「等 8 秒才告诉你设备异常」。机型名
    在设备健康时就读过、缓存在 _model_cache 里，这里只查缓存。

    为什么要带尾段：同型号插两台时两条报错会写成同一个名字，用户分不清是
    哪台掉了 —— 而报错恰恰是他最需要分清的时候。
    """
    s = (serial or "").strip()
    if not s:
        return "设备"
    return _device_label(_model_cache.get(s, ""), s, True)


def _device_entries(devs: list[tuple[str, str]]) -> list[dict]:
    """ /api/status.devices 的内容：serial / state / model / label。

    label 是给界面直接用的唯一名（见 _device_label）；model 保留原始机型名，
    兼容只认 model 的老前端。
    """
    names: dict[str, str] = {}
    online = [s for s, st in devs if st == "device"]
    # 每台要读一次 getprop（一次往返 0.07 秒，半死设备会顶到 8 秒超时）。串行读
    # 的话总耗时是各台相加：两台同型号插一起、其中一台 transport 半死，另一台的
    # 机型名得等它超时才出来，这段时间前端只能显示「设备 · 尾号」，看着就像
    # 「明明插着却识别不到」。并发读，总耗时退化成最慢的那台。
    if len(online) > 1:
        got: dict[str, str] = {}
        got_lock = threading.Lock()

        def _read_one(serial: str) -> None:
            name = _device_model(serial)
            with got_lock:
                got[serial] = name

        workers = [threading.Thread(target=_read_one, args=(s,),
                                    name=f"devname-{s[-4:]}", daemon=True)
                   for s in online]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        names.update(got)
    for serial, state in devs:
        if serial in names:
            continue
        # 掉线/未授权设备不读型号：读也读不到，还会让每次轮询都白跑一次 adb 往返
        names[serial] = _device_model(serial) if state == "device" else ""
    counts: dict[str, int] = {}
    for serial, _state in devs:
        key = names[serial].strip().lower()
        counts[key] = counts.get(key, 0) + 1
    return [
        {
            "serial": serial,
            "state": state,
            "model": names[serial],
            "label": _device_label(names[serial], serial,
                                   counts.get(names[serial].strip().lower(), 0) > 1),
        }
        for serial, state in devs
    ]


def _find_scrcpy_async() -> str | None:
    """`_find_scrcpy()` 的非阻塞版：只在后台线程里扫一次，状态接口立刻返回。

    为什么必须这样：`_find_scrcpy` 会去 `D:\\`、`C:\\Program Files` 这类根目录
    各扫一层 `*/scrcpy.exe`。冷缓存时这一步在机械盘上能卡十几秒，而
    `/api/status` 是前端每 3~5 秒拉一次的接口 —— 于是整个页面「连设备都检测
    不出来」，报错却是超时，根本不像 scrcpy 的问题（实测踩过）。

    扫描结果沿用 `_scrcpy` 缓存：第一次返回 None（前端先禁用按钮），
    后台扫完之后的下一轮轮询就能拿到真路径。
    """
    global _scrcpy
    if _scrcpy is not _SCRCPY_UNSET:
        return _scrcpy  # type: ignore[return-value]

    def _work() -> None:
        try:
            _find_scrcpy()
        except Exception:  # noqa: BLE001 —— 扫描失败就当没找到，不该影响状态接口
            pass

    threading.Thread(target=_work, name="find-scrcpy", daemon=True).start()
    return None


def _device_model_info(dev) -> dict:
    """读设备型号并判断是否 NOTE 系列（纪念日策划案卡在 NOTE 系列上不出卡）。

    为什么不能只看 `ro.product.model`：实测这台机器它返回的是 `XYZ`
    （厂商占位名），真正的型号藏在别的属性里：
        ro.product.device      = Infinix-X6766
        ro.product.name        = X6766-OP
        ro.build.product       = Infinix-X6766
        ro.product.odm.model   = Infinix X6766
    所以把几个字段拼起来一起匹配型号编号。

    NOTE 系列判据：型号串里出现 `X6766` / `X6765` / `X6878` 这类 **X+4 位数字**，
    且属于已知 NOTE 型号集。用「已知集合」而不是「X\\d{4} 正则」是故意的：
    以后遇到新的 NOTE 型号，往 NOTE_MODELS 里加一行就行，不会误伤别的机型。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _model_info_cache.get(serial)
    if hit and now - hit[0] < 30:
        return hit[1]

    keys = ("ro.product.model", "ro.product.device", "ro.product.name",
            "ro.build.product", "ro.product.odm.model", "ro.product.marketname",
            "ro.tranos.version")
    props: dict[str, str] = {}
    # 走 _read_props：一次 getprop 就把六条全拿到，而且带 8 秒超时。
    # 以前是六条串行 dev.shell("getprop <key>")，每条默认 600 秒 socket
    # 超时 —— 插两台时只要有一台半死，/api/status 就整条挂住。
    if serial:
        try:
            all_props = _read_props(serial)
            props = {k: (all_props.get(k) or "").strip() for k in keys}
        except Exception:  # noqa: BLE001 —— 读不到当作未知，别拖垮状态接口
            props = {}
    if not any(props.values()):
        # 兜底也走 _probe_shell：能走到这里通常正是 transport 半死的时候，
        # 用 dev.shell() 的 600 秒 socket 超时会把状态接口彻底拖死。
        for k in keys:
            props[k] = _probe_shell(dev, f"getprop {k}")
    blob = " ".join(v for v in props.values() if v).upper()

    hit = next((m for m in NOTE_MODELS if m.upper() in blob), "")
    out = {
        "model": props.get("ro.product.model", ""),
        "device": props.get("ro.product.name") or props.get("ro.product.device", ""),
        "props": props,
        "is_note": bool(hit),
        "note_match": hit,
        "tranos_version": props.get("ro.tranos.version", ""),
        "is_17_1": bool(re.search(r"(?:^|[^0-9])17\.1(?:\.|$)",
                                 props.get("ro.tranos.version", ""), re.I)),
    }
    _model_info_cache[serial] = (now, out)
    return out


def _device_root(dev) -> dict:
    """检测设备是否 root（停电建议三张卡要求 root 版设备）。

    为什么需要它：`power_outage_warning` / `power_outage_saving` /
    `power_outage_restore` 要向 `com.transsion.tranradionet/.tce.TceService`
    发 action，该服务受 `signature|privileged` 的 `START_TCE_SERVICE` 保护，
    普通 `shell` 用户会被拒。以前是场景跑到一半才在 `_check_root()` 里抛错，
    白等一两分钟；现在开跑前就检测，前端把按钮置灰并小字提示。

    判据：`adb shell id` 输出里有 `uid=0`。实测 X6766 普通机是
    `uid=2000(shell)`；userdebug/eng 版或执行过 `adb root` 的才是 `uid=0(root)`。

    10 秒缓存，避免每 3~5 秒的状态轮询都跑一次 adb。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _root_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"is_root": None, "uid": ""}
    try:
        uid = _probe_shell(dev, "id")
        out["uid"] = uid[:80]
        if uid:
            # 只认开头的 uid=0（避免把 gid=0 之类误判成 root）
            head = uid.split(" ", 1)[0]
            out["is_root"] = head.startswith("uid=0")
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _root_cache[serial] = (now, out)
    return out


def _device_fans(dev) -> dict:
    """检测设备是否 FANS 版（国内火车/航班出行管线的总开关）。

    为什么需要它：出行卡里有一部分（待出行接驳卡、火车检票口卡、航班出行卡）
    走的是 **国内管线 TrainChinaUtils / FlightManager**，而 `EventManager.shouldRunChinaTrainPipeline()`
    的判据就是 `persist.sys.fans.support == "1"`。非 FANS ROM 上这条线整条不执行，
    卡片永远出不来 —— 与其跑一半才发现，不如开跑前就检测、前端把按钮置灰并写明原因。

    注意：真实链路入口已经改成「root 机自动 setprop 补齐」（trip_environment.
    ensure_fans_pipeline），这里读到的仍然是**跑之前的原始状态**，只用于给前端
    展示，不再作为能不能跑的唯一判据。

    判据：`getprop persist.sys.fans.support` 为 `"1"`。这正是
    FeedbackUtils.IS_FANS_ROM 读的同一个属性，与运行时行为一致。

    `is_fans` 为 `None` 表示读不到 —— 这时前端**不**拦，宁可放行也不误判。
    10 秒缓存，避免每 3~5 秒的状态轮询都跑一次 adb。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _fans_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"is_fans": None, "prop": ""}
    try:
        prop = _probe_shell(dev, "getprop persist.sys.fans.support")
        out["prop"] = prop
        if prop != "":
            out["is_fans"] = prop == "1"
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _fans_cache[serial] = (now, out)
    return out


def _adb_devs() -> list[tuple[str, str]]:
    """实时设备列表 [(serial, state)]，state ∈ device / offline / unauthorized。

    每次都重新查 adb，不缓存——设备随时可能插拔/换机。
    列表为空且距上次自愈超过 10 秒时，先 start-server，再不行就 kill+start 恢复僵死的 adb。
    """
    global _last_adb_chase

    def _list() -> list[tuple[str, str]]:
        # 一条命令拿全表（见 _ADB_CLIENT 的注释）。以前的写法是遍历
        # device_list() 再逐台 get_state()：任何一台抛 AdbError（拔线瞬间、
        # transport 重注册的半秒里，列表里还可能留着上一个串号）都会被下面
        # 的 except 吞成「一台都没有」——插着两台同型号机时，用户看到的就是
        # 「未检测到设备…正在自动重连」。而且逐台往返的次数随设备数线性涨，
        # 状态接口每 3~5 秒就要问一次。
        try:
            return [(i.serial, i.state) for i in _ADB_CLIENT.list()]
        except Exception:
            return []

    devs = _list()
    if devs or time.time() - _last_adb_chase < 10:
        return devs
    _last_adb_chase = time.time()
    # 只做 start-server，绝不再 kill-server：一杀 adb server，所有 transport
    # 立刻消失，正在跑的场景会集体报 `device 'xxx' not found` 直接整场报废
    # （实际踩过：一轮 tick 到一半突然 AdbError: device not found）。
    # 运行中更不许自愈，等这一轮跑完再说。
    # 多设备并发下判据变成「任意一台在跑」：只要有场景在跑，自愈就可能把
    # 其它设备正在用的 transport 一并掐掉，所以照样不许动。
    if _any_running():
        return devs

    def _start(exe: str, env: dict | None = None) -> int:
        """起一次 daemon，返回进程返回码（0 = 成功）。"""
        try:
            return subprocess.run([exe, "start-server"], capture_output=True,
                                  timeout=15, env=env).returncode
        except Exception:
            return -1

    # 用解析出来的 adb 绝对路径：打包后 PATH 里没有 adb，只有资源目录里那份
    rc = _start(_ADB or "adb")
    if rc != 0:
        # 内置 adb 36.0.0 起 daemon 时必定写 `<TEMP>\adb.log`；某些机器上
        # 这个路径对 detached daemon 不可写（`cannot open adb.log: Permission
        # denied`），于是 daemon 直接退出，所有 adb 命令报 cannot connect to
        # daemon —— 设备明明插着却「检测不到」。
        # 判定不能用 Python 写文件（实测 Python 能写、adb 仍失败），只能用
        # 上面这次 start-server 的真实返回码，失败就换到应用目录旁再试一次。
        alt = runtime_paths.adb_temp_dir()
        if alt is not None:
            env = dict(os.environ)
            env["TMP"] = env["TEMP"] = str(alt)
            if _start(_ADB or "adb", env) == 0:
                # 后续 adbutils / phone_ctl 都继承本进程环境，保持一致
                os.environ["TMP"] = os.environ["TEMP"] = str(alt)
    return _list()


def get_device(serial: str | None = None) -> Device:
    """拿到某台设备的 Device 句柄。多设备下按串号各管各的。

    * 传了 serial：就要这台。它掉线/没授权**直接报错**，绝不悄悄换成别的机器 ——
      否则 A 设备的任务会跑到 B 设备上去。
    * 没传：沿用老语义 —— 前端指定的 _selected，失效则取第一台在线设备。

    句柄缓存在各自的 Session 里，同时把 adb 侧日志接到那台设备自己的事件流，
    这样日志不会串到别的设备上。
    """
    devs = _adb_devs()
    good = [s for s, st in devs if st == "device"]
    want = str(serial or "").strip()
    if not good:
        if devs:
            first, st = devs[0]
            raise UiError(f"{_err_name(first)} 状态异常（{st}）：请在手机上点击「允许 USB 调试」，稍候自动重连。")
        raise UiError("未检测到设备。请确认：USB 已连接、已开启 USB 调试、并在手机弹窗点了「允许」。")
    if want and want not in good:
        st = dict(devs).get(want) or "offline"
        raise UiError(f"{_err_name(want)} 状态异常（{st}）：请在手机上点击「允许 USB 调试」，稍候自动重连。")
    if not want:
        want = _selected if (_selected and _selected in good) else good[0]
    sess = _session(want)
    if sess.dev is None or sess.dev.serial != want:
        sess.dev = Device(
            serial=want,
            log=lambda m, _sess=sess: _sess.emit({"t": "log", "no": 0, "msg": m}))
    return sess.dev


def _scenarios_json() -> list[dict]:
    """给前端的场景清单（去掉不可序列化的 module）。

    分组优先用场景自带的 group 字段；不写则沿用旧规则：
    festival_* 归入「节日祝福卡片」，其余日历类归入「重要日卡片」。
    这样以后新增 30+ 种卡片时，只要在 SCENARIOS 里写 group / retryable / icon
    就能直接出现在左侧目录里，前端不需要改代码。"""
    out = []
    for s in SCENARIOS:
        item = {k: s[k] for k in ("id", "title", "tag", "desc", "params", "specs")}
        # 机型不支持的场景仍然列在目录里（保留完整性），但带一句说明，
        # 前端据此在卡片上打标并禁用「一键运行」，免得白等两分钟。
        if s.get("unsupported_note"):
            item["unsupported_note"] = s["unsupported_note"]
        # 「未完成」和「此机型不支持」是两件事：前者是功能本身还没做出来
        # （目前没有这样的场景，视频省存储卡已实现），后者是这台机器跑不了。
        # 分开一个字段，前端才能用不同的措辞和颜色，也不必按机型实时置灰。
        if s.get("wip_note"):
            item["wip_note"] = s["wip_note"]
        item["group"] = s.get("group") or (
            "节日祝福卡片" if s["id"].startswith("festival_") else "重要日卡片")
        # 卡片运行所在的云环境（目录/舞台上的小字标注用）
        item["env"] = _scenario_env(s)
        item["retryable"] = bool(s.get("retryable", not s["id"].startswith("festival_")))
        # 频控元信息：前端据此说明「这张卡多久能再触发一次」，并在失败弹窗里
        # 说清「已经自动顺延了多久」。freq 为 None 的卡没有自动重试。
        _freq = freq_control.freq_of(s["id"])
        if _freq is not None and not (s["id"].startswith("train_") or s["id"] in ("flight_reminder", "baggage_carousel")):
            item["freq"] = {"unit": _freq[0], "step": _freq[1],
                            "max": _freq[2],
                            "label": freq_control.unit_label(_freq[0], _freq[1])}
        # 所有场景统一追加「触发语言」——共 25 张卡片，逐个写进 params 会漏，
        # 而且以后新增场景又要记得补。这里集中注入，参数校验那边也自动放行。
        keys = [p["key"] for p in item["params"]]
        if "locale" not in keys:
            item["params"] = list(item["params"]) + [dict(LOCALE_PARAM)]
        for opt in ("icon", "accent"):
            if s.get(opt):
                item[opt] = s[opt]
        out.append(item)
    return out


def _allowed_params(sce: dict, params: dict) -> dict:
    """只接受该场景声明过的参数；time 类型对应 hour + minute 两个键。

    offset_months 是前端「重新触发」专用参数（目标日期平移 N 个月）；
    retry 也是「重新触发」专用开关：卡片未触发后点重试时置 1，
    后端据此在跑卡片之前先 pm clear 两个原子服务；
    sce["hidden"] 是隐藏参数（如纪念日场景的 ev_value），不显示在表单里，
    但允许随请求下发，且缺失时填入默认值。"""
    keys: set[str] = set()
    numeric: dict[str, str] = {}   # key -> "int" / "float"，按声明的类型强制转
    for p in sce["params"]:
        if p["type"] == "time":
            keys.update(("hour", "minute"))
            numeric["hour"] = numeric["minute"] = "int"
        else:
            keys.add(p["key"])
            if p["type"] == "number":
                numeric[p["key"]] = "float" if isinstance(p.get("value"), float) else "int"
    keys.add("offset_months")
    numeric["offset_months"] = "int"
    keys.add("retry")
    keys.add("locale")     # 触发语言：跑之前把系统语言切过去
    keys.add("festival")   # 节日场景可指定单个节日（如 "duanwu"），留空遍历全部
    # 频控相关（_wire_freq_params 只注入给登记过频控的场景，但这里一律放行：
    # 老前端/脚本仍可能带着这两个键来，直接丢掉会让「第 2 次触发」静默失效）。
    keys.add("trigger_no")
    keys.add("auto_retry")
    if sce.get("id") == "smart_traffic":
        keys.difference_update({"trigger_no", "auto_retry"})
    hidden = sce.get("hidden", {})
    keys.update(hidden)
    out = {k: params[k] for k in keys if k in params}
    for k, v in hidden.items():
        out.setdefault(k, v)
    # 表单/接口拿到的一律是字符串，场景里却直接做 timedelta(days=...)、
    # range()、f"{x:02d}" 之类的数值运算，不在这里转就会炸
    # （实际踩过：TypeError: unsupported type for timedelta days component: str）。
    # 但 hour/minute 可能是 "9:30" 这种合并写法（场景里 _to_hm 负责拆），
    # 这种原样往下传，只有纯数字才在这里转。
    for k, kind in numeric.items():
        if k not in out:
            continue
        v = out[k]
        if isinstance(v, (int, float)):
            continue
        s = str(v).strip()
        if s == "":
            continue
        try:
            num = float(s)
        except ValueError:
            if k in ("hour", "minute"):
                continue          # 交给场景里的 _to_hm 拆
            raise UiError(f"参数 {k}={v!r} 不是合法数字")
        out[k] = int(num) if kind == "int" else num
    return out


def _confirm_impl(dev, scenario_id: str, r, emit, ctrl) -> bool:
    import io  # 确保 io 在整个函数作用域可用（下面多个分支都用到）
    """场景线程的确认回调：**自动**识别卡片是否出来了，不再问人。

    以前这里会发一个 confirm 事件、阻塞等前端点「已触发 / 未触发」。
    现在改成：拿当前场景声明的关键词（SCENARIOS[*].card_keywords），
    回桌面首页，在**智慧建议小部件**里一张一张滑轮播去找。
    命中就现场截取小部件里的卡片、存进卡片库并返回 True；翻完一轮没有才
    返回 False。

    重要：锁屏 / 顶部灵动岛的原子卡片（atomic_title）是另一种 UI，
    不能当作智慧建议卡片截图归位。哪怕锁屏文案与目标关键词一致，也必须
    继续回桌面找真正的智慧建议卡片，不能用锁屏图片冒充。

    三个决定行为的细节：

    * **没有声明关键词的场景**（例如弹窗类、锁屏通知类）直接返回 True ——
      和以前「不调用就是通过」的行为一致，不能因为识别不了就判失败。
    * **自动识别失败也不弄死整轮流程**：返回 False 只会让前端显示「未触发」，
      场景本身的步骤都跑完了。真正的报错仍然走异常。
    * **找不到就清桌面状态重来**：每轮识别若上一轮没命中，只 `pm clear
      com.transsion.launcher3`（小部件布局/轮播位置，清了会自己重建）。
      **绝不清 atomicbrain / atomiccore**：实测清一次 atomiccore 会让 TACS 的
      `getImportantCardConfig` 从 cardsCount=5 掉到 0，之后所有卡都发不出来、
      只能重启手机恢复（详见 freq_control 模块注释）。以前这里清三条，
      结果就是「跑失败一次之后连着几轮全失败」。节日卡片（festival_*）因为
      要联网拉节日数据、生成最慢，亮屏后先安静等 7 分钟再决定要不要清；
      其它卡片仍是 90 秒快速失败，不跟着干等。
    * 可被暂停/结束打断：识别期间穿插检查，点了「结束」能立刻停。

    多设备并发下它不再读任何全局：设备句柄、场景 id、事件出口、控制开关
    全部由调用方（Session.run_scenario）按这台设备传进来 —— 两台设备同时
    认卡时，日志、暂停/结束、卡片入库各走各的。
    """
    sid = scenario_id
    sce = SCENARIOS_BY_ID.get(sid) or {}
    # 先保存本次解锁的目标规则结果，翻完轮播后 logcat 可能已被覆盖。
    important_rule = freq_control.IMPORTANT_RULES.get(sid)
    important_blockers = (freq_control._recent_rule_blockers(dev, rule_id=important_rule)
                          if important_rule else None)
    keywords = sce.get("card_keywords") or ()
    # 有的卡片标题里带随机名字，要等场景跑到一半才知道 —— 允许写成回调
    if callable(keywords):
        keywords = keywords(r)
    keywords = tuple(k for k in (keywords or ()) if k)
    if not keywords:
        emit({"t": "log", "no": r._no,
              "msg": "本场景没有登记卡片文案，跳过自动识别（按已触发处理）"})
        return True

    emit({"t": "log", "no": r._no,
          "msg": "自动识别桌面智慧建议卡片（滑动轮播），无需人工确认…"})
    if dev is None:
        try:
            dev = get_device()
        except Exception as exc:  # noqa: BLE001
            emit({"t": "log", "no": r._no, "msg": f"自动识别跳过：取不到设备（{exc}）"})
            return True

    log = lambda m: emit({"t": "log", "no": r._no, "msg": m})

    # 场景自己跑的时候可能**已经认到卡**了（生活服务卡片会边发事件边实时盯
    # 小部件，见 scenario_app_suggest._watch_card）。这种情况下直接把那张
    # 卡拿过来入库，绝不再回头重扫 —— 用户口径是「只要识别到了就报成功，
    # 然后停止任务」。不这么短路的话，已经出卡还要再走一遍这里最长 90 秒
    # 的识别循环，白等还会把卡片轮播划走。
    hit = getattr(r, "pre_hit", None)
    if hit is not None:
        log(f"场景运行中已实时认到卡片「{hit.text}」（关键词 {hit.keyword}），"
            f"直接入库，不再重复扫描")

    # 只接受桌面智慧建议卡片。锁屏快照仅用于诊断日志，绝不能作为归位图片。
    lock_texts = list(getattr(r, "lock_texts", None) or [])
    if lock_texts:
        log(f"锁屏原子卡片文案（不作为智慧建议图片）：{' / '.join(lock_texts)}")

    # ── 识别主循环：找不到就清缓存重来 ──────────────────────────────
    #
    # 卡片没出来不一定是真的出不来，更多时候是：
    #   * 小部件还没渲染完（改完系统时间 / pm clear 之后要几十秒）；
    #   * 智慧建议轮播被旧状态卡住（launcher 的 SharedPreferences 里记着
    #     上一轮被划走的卡）；
    #   * 原子服务的节日/规则数据拉取失败后退避（实测 backoff 最长 1 小时，
    #     但 pm clear 会让它重新初始化）。
    #
    # 按用户定的策略，两条规则分开：
    #   * **三条 pm clear**（launcher3 / atomicbrain / atomiccore，和网页点
    #     「没出卡重试」完全同一套命令）加进**所有**卡片的重试链路；
    #   * **节日卡片（festival_*）亮屏之后先安静等 7 分钟再清缓存** ——
    #     实测节日卡是联网拉节日数据后再渲染的，亮屏那一刻往往还没画出来；
    #     这时候立刻 pm clear 会把正在生成的卡片打断，越清越不出。所以先
    #     只「看一眼」（dump 控件树，不动缓存），7 分钟仍没看到才清数据、
    #     翻下一张（节日卡基本只有一次出卡机会，清早了就白跑一张）。
    #     其它卡片保持 90 秒快速失败，不跟着干等。
    is_festival = sid.startswith("festival_")
    # 总结类卡片（月度 / 年度体验报告）**绝不能** pm clear：它们靠系统定时 +
    # 云端下发渲染，而 `pm clear com.transsion.launcher3` 会把桌面重置成出厂
    # 状态，智慧建议小部件整个消失 —— 之后每一轮都只能读到空小部件，重试必然
    # 失败（实测月度卡：第 1 轮没命中后清了一次缓存，后面 9 轮全是「小部件里
    # 没有卡片文案」，白等 90 秒）。这类场景改成「只轮询、不清缓存」。
    no_cache_clear = bool(sce.get("no_cache_clear")) or bool(getattr(r, "preserve_frequency", False))
    FESTIVAL_QUIET_SEC = 7 * 60        # 亮屏后先安静等这么久，不许清数据
    QUIET_POLL_SEC = 60                # 安静期每隔多久看一眼（只看不清）
    # 节日卡只跑一个安静期：7 分钟没出就判「这张没出」，清完数据交给
    # 采集脚本翻下一张（而不是在同一张卡上继续耗）。
    DEADLINE_SEC = FESTIVAL_QUIET_SEC if is_festival else (
        150 if no_cache_clear else 90)
    ROUND_GAP = 12 if is_festival else 6   # 清数据后给 launcher 重建的时间
    started = time.time()
    round_no = 0
    # 每一轮识别时「看到过、但不是我们要的卡」的最新文案（见下面循环里的
    # last_texts 参数）：失败原因判定优先用它，比失败后补一次 dump 可靠。
    seen_texts: list[str] = []
    # 整轮识别里最多只重启一次桌面进程（见下面循环）：每轮都重启等于把刚
    # 渲染出来的卡反复刷掉，还会让 launcher 长时间停在重建态。
    launcher_restarted = False
    quiet_until = started + FESTIVAL_QUIET_SEC if is_festival else started

    if is_festival:
        log(f"亮屏后先安静等待 {FESTIVAL_QUIET_SEC // 60} 分钟（期间不清任何数据，"
            f"等节日卡片自己渲染出来；{FESTIVAL_QUIET_SEC // 60} 分钟后仍没出就"
            f"清数据、翻下一张）")
    elif no_cache_clear:
        log(f"总结类卡片：等待 {DEADLINE_SEC}s 期间只轮询、不清缓存"
            f"（清 launcher 会让智慧建议小部件消失，反而再也认不到卡）")

    while hit is None and time.time() - started < DEADLINE_SEC:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if ctrl["paused"]:
            return True      # 暂停中不折腾设备，交给用户继续时再跑
        round_no += 1
        left = int(DEADLINE_SEC - (time.time() - started))
        in_quiet = time.time() < quiet_until
        phase = "，安静期不清数据）" if in_quiet else "）"
        log(f"第 {round_no} 轮识别（剩余约 {left}s{phase}…")
        # 先花 ~2.5s 只看**当前这一屏**的卡片：实测绝大多数情况下卡就在眼前，
        # 而 find_card_anywhere 要从头翻满轮播，单次要 6.7~10.5s。
        # 先快后全，命中就立刻收工（用户要求：识别到了马上报成功）。
        # seen_texts 全程收集「渲染出来了但不是目标卡」的文案：失败之后
        # 那一刻再 dump 经常读到空屏（轮播正在切换），只能靠这里留下的线索
        # 判断是早安卡占位、还是素材根本没就绪。
        hit = card_probe.find_card_fast(dev, keywords, log=log,
                                        last_texts=seen_texts)
        if hit is None:
            hit = card_probe.find_card_anywhere(dev, keywords, log=log,
                                                last_texts=seen_texts)
        if hit:
            break
        if important_blockers == ["35"]:
            log("目标重要日规则未匹配，已查完桌面轮播，跳过重启桌面")
            break

        # 没找到，分三种情况：
        #   * **安静期**（只有节日卡有）：只歇一会儿再看，**不清任何数据**；
        #   * **总结类卡片**（no_cache_clear）：同样只轮询，**绝不清缓存** ——
        #     清 launcher 会把智慧建议小部件整个删掉，之后再也认不到卡；
        #   * 其它卡片：沿用老策略 —— 三条 pm clear 后重试，90 秒快速失败。
        if time.time() - started >= DEADLINE_SEC:
            break
        if in_quiet:
            wait = min(QUIET_POLL_SEC, max(1, int(quiet_until - time.time())))
            log(f"安静期：卡片还没出来，{wait}s 后再看一眼（不清数据）")
            for _ in range(wait):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(1)
            continue
        if no_cache_clear:
            log("总结类卡片：不清缓存，8s 后再看一眼（清 launcher 会让小部件消失）")
            for _ in range(8):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(1)
            continue
        # ⚠ 这里原来跑的是 clear_atomic_services()（三条 pm clear，含 atomiccore）。
        # 实测它是有毒的：清一次 atomiccore，TACS 的 getImportantCardConfig 就从
        # cardsCount=5 掉到 0，之后所有卡都发不出来，只有整机重启才恢复。
        # 后来退一步改成只清 launcher3 —— **一样有毒**：清完智慧建议小部件会退化
        # 成 2x2 的 app_icon 图标格，卡片文案全空，还是得重启手机。「一键运行」
        # 失败一次就把设备搞成后续全失败的状态，正是用户反馈的「前端总能报些
        # 奇奇怪怪的错、再也触发不出卡」的主因。
        #
        # 现在改成「重启桌面进程」：保留 SharedPreferences 里的小部件布局与绑定，
        # 只让 launcher 重建视图，实测不会掉进图标格。而且一次识别最多只重启
        # 一次 —— 每轮都重启等于每轮都在把刚渲染出来的卡刷掉。
        if not launcher_restarted:
            launcher_restarted = True
            log("本轮没找到，重启桌面进程刷新小部件（保留布局，不动原子服务）后重试")
            freq_control.apply_clear(dev, "launcher", log=log)
        else:
            log("本轮没找到，桌面已经刷新过，再等一轮（不再反复重启桌面）")
        for _ in range(ROUND_GAP // 3):
            if ctrl["stop"]:
                raise ScenarioStopped("用户结束场景")
            time.sleep(3)

    if not hit:
        # ── 锁屏诊断（只记日志，不入库）────────────────────────────
        # 重要日卡片（生日/纪念日/考试/观演/重要日提醒）在锁屏上确实也有一张
        # 原子卡片，但那是 systemui 的另一套版式，**和桌面智慧建议小部件不是
        # 同一个 UI**。以前这里拿整屏锁屏截图当卡片图入库（顺带 _art 没 import
        # → 圆角/裁切全部抛异常被吞），落进卡片库的是 1208x2644 全屏壁纸原图，
        # 前端「卡片实拍」里就出现几张看不清的锁屏截图（用户实测反馈）。
        # 现在只把锁屏文案记进日志当诊断证据，图片一律只认桌面智慧建议紧框；
        # 桌面确实没出卡就如实报失败，让采集脚本重跑，而不是拿锁屏图凑数。
        lockshot = _last_lockscreen_shot(_session(getattr(dev, "serial", "") or "").events)
        if lockshot:
            _txt = ""
            _sess = _session(getattr(dev, "serial", "") or "")
            for _e in reversed(_sess.events):
                if _e.get("t") == "log" and "锁屏卡片文案" in (_e.get("msg") or ""):
                    _txt = _e["msg"]
                    break
            if any(k in _txt for k in keywords):
                log(f"锁屏上出现了目标卡片（{_txt[:80]}），但锁屏原子卡片与桌面"
                    f"智慧建议不是同一个版式，不作为卡片实拍图入库 —— 本轮按"
                    f"「桌面小部件没出卡」处理，重跑即可")
            else:
                log("锁屏截图未命中关键词（仅诊断，不入库）")
        # ── 锁屏诊断结束 ──────────────────────────────────────────
        log(f"等了 {int(time.time() - started)}s（{round_no} 轮）仍未找到智慧建议卡片"
            f"（关键词 {tuple(keywords)}）")
        # ── 失败原因：先给结论，再决定怎么重试 ──────────────────────
        # 这一层是「自动重试」的前提：光知道「没出卡」选不了动作（是等一会儿、
        # 推时间、还是清缓存？），必须先把频控 / 占位窗口 / 渲染没跟上分开。
        # 判定失败绝不能连累重试流程，整段兜住异常。
        _reason, _reason_text = "", ""
        try:
            # 优先用识别过程中已经看到的文案（失败那一刻 dump 常常是空屏）；
            # 没有才现 dump 一次。两条都拿不到就降级成 not_rendered。
            _widget_texts: list[str] = [t for t in seen_texts if t]
            if not _widget_texts:
                try:
                    _nodes = dev.dump()
                    _wbox = card_probe.find_widget(_nodes)
                    if _wbox:
                        _widget_texts = card_probe.card_area_texts(_nodes, _wbox)
                except Exception as _exc:  # noqa: BLE001 —— 拿不到桌面文案就少一条线索
                    log(f"读桌面小部件文案失败（原因判定会降级）：{_exc}")
            if _widget_texts:
                log(f"识别过程中看到过的小部件文案：{' / '.join(_widget_texts[:4])}")
            _reason, _reason_text = freq_control.classify_failure(
                dev, keywords,
                lock_texts=getattr(r, "lock_texts", None),
                morning_texts=_widget_texts,
                blockers=important_blockers,
                rule_id=important_rule or sce.get("rule_id") or getattr(sce.get("module"), "RULE_ID", None))
            log(f"没出卡的原因：{_reason_text}")
        except Exception as _exc:  # noqa: BLE001 —— 原因判定是锦上添花
            log(f"原因判定失败（不影响重试）：{_exc}")
        if _reason == "daily_quota" and not ctrl["stop"]:
            raise DailyQuotaFull(_reason_text)
        # 节日卡失败后**绝不清 atomicbrain / atomiccore，也不再 pm clear launcher3**：
        #
        # 节日卡的配置和素材是 atomicbrain 联网下载的（logcat 里
        # `TAB.CardDataManager: getHolidayCardConfig ... cardsCount=11` 之后
        # `TAB.CardDownloader` 把每张 HOLIDAY_*_bg.png / _effect.mp4 存到
        # files/cards/）。`pm clear atomicbrain` 会把这份刚下好的素材一起删掉，
        # 下一张卡就得重新联网下载 —— 表现就是「越清越不出」，一张接一张失败。
        #
        # launcher3 以前被认为「只存小部件布局，清它安全」，实测**不安全**：清完
        # 智慧建议小部件会退化成 2x2 的 app_icon 图标格，卡片文案全空，得重启
        # 手机才恢复。节日卡一轮要重试七分钟，清一次就再也认不到卡，反而更差。
        # 所以这里只重启桌面进程（保留布局，让视图重建）。
        if is_festival:
            log("重启桌面进程刷新小部件（保留布局，不去动 atomicbrain 已下载的素材）")
            try:
                dev.restart_launcher()
            except Exception as exc:  # noqa: BLE001
                log(f"重启桌面进程失败（不影响翻下一张）：{exc}")
            for _ in range(max(1, ROUND_GAP // 3)):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(3)
        emit({"t": "card", "no": r._no, "ok": False, "scenario": sid,
              "reason": _reason, "reason_text": _reason_text})
        # 自动识别失败也要落进 confirm_state：判据是 result.confirmed_ok === false，
        # 后端据此决定要不要自动换时间重跑、前端据此报原因。
        # 以前这里只发 card 事件、不写 confirm_state，导致自动识别路径下
        # confirmed_ok 恒为 None，重试逻辑永远不触发（用户实测反馈）。
        with _lock:
            sess = _session(getattr(dev, "serial", "") or "")
            sess.confirm_state["ok"] = False
            sess.confirm_state["reason"] = _reason
            sess.confirm_state["reason_text"] = _reason_text
        return False
    log(f"第 {round_no} 轮命中，共用时 {int(time.time() - started)}s")

    # 命中即结算：先写 confirm_state / emit card，让前端（主窗 + 悬浮小窗）
    # 立刻看到识别成功；截图/抠图/入库放到守护线程里慢慢做。
    # 2026-12-15 的「停电恢复卡命中后一直运行中」就是命中后卡在截图链的
    # adb 调用上（shell/sync 都没有超时），场景线程十几分钟回不来，
    # 前端只能等 run 结束（result.confirmed_ok）才结算成功。
    with _lock:
        sess = _session(getattr(dev, "serial", "") or "")
        sess.confirm_state["ok"] = True
    emit({"t": "card", "no": r._no, "ok": True, "scenario": sid,
          "text": hit.text, "keyword": hit.keyword, "where": hit.where,
          "has_shot": False})
    log(f"已识别：{hit.where} / 「{hit.text}」")
    _spawn_hit_card_art(dev, sid, sce, hit, log)
    return True


def _spawn_hit_card_art(dev, sid: str, sce: dict, hit, log) -> None:
    """命中结算之后的旁路：起守护线程截图/抠图/入库（不阻塞场景返回）。"""
    def run() -> None:
        try:
            _save_hit_card_art(dev, sid, sce, hit, log)
        except Exception as exc:  # noqa: BLE001
            log(f"卡片截图入库失败（不影响判定）：{type(exc).__name__}: {exc}")
    try:
        threading.Thread(target=run, name="card-art", daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        log(f"卡片截图线程启动失败（不影响判定）：{type(exc).__name__}: {exc}")


def _save_hit_card_art(dev, sid: str, sce: dict, hit, log) -> None:
    # 命中：截图 → 抠成透明圆角卡片 → 存进卡片库。
    # 截图失败不影响判定（控件树里的文案已经是足够的证据）。
    #
    # 为什么必须抠：整屏 1208x2644 缩到 36px 什么也看不清，直接裁成方块
    # 又会带着桌面的黑底/壁纸。这里按卡片本体的紧框裁切再画圆角 alpha，
    # 前端拿到的就是可以直接贴的素材（和 public/cards/ 里的设计稿一致）。
    #
    # 图源始终是桌面智慧建议小部件的当前画面。禁止用锁屏截图代替：
    # 锁屏原子卡片与桌面智慧建议卡片不是同一个 UI。
    png = _safe_screenshot(dev)
    # 只有真的抠成了才入库。以前这里是 `if png:` 直接 record —— 一旦 hit.box
    # 为空或抠图/兜底两路都抛错，落进卡片库的就是**整屏截图**（1208x2644）。
    # 2026-11 那 5 张坏素材就是这么来的：整屏图被当成卡片素材拷进了
    # web-src/public/cards/，前端 512 的坑里塞进一张全屏图，缩到 36px 什么也看不清。
    # 宁可这一轮不入库（前端显示「还没采集」），也不能塞一张错的进去。
    if png and hit.box:
        try:
            png = card_art_worker.crop(png, hit.box, sid)
        except Exception as exc:
            log(f"卡片裁切失败，本轮不入库：{exc}")
            png = b""
    elif png:
        log("没量到卡片框，本轮不入库（避免把整屏截图存成卡片素材）")
        png = b""
    entry = {}
    if png:
        # 记下这张图是在哪种系统语言下拍的：会随语言换文案的卡（火车出发 / 节日）
        # 前端要把它当「真机实拍」区分出来，不能拿去顶掉中/英/阿素材图。
        # 读不到语言就留空，只是少一个标签，不影响入库。
        try:
            _shot_lang = locale_kit.locale_family(locale_switch.read_locale(dev))
        except Exception:  # noqa: BLE001
            _shot_lang = ""
        entry = card_gallery.record(
            sid, title=sce.get("title") or sid, png=png,
            text=hit.text, keyword=hit.keyword, where=hit.where,
            serial=getattr(dev, "serial", "") or None, lang=_shot_lang)
    if entry:
        log(f"卡片截图已存入卡片库（{entry.get('file')}）")
    else:
        log("已识别，但没有卡片图可入库")


def _safe_screenshot(dev) -> bytes:
    """截图，失败返回 b""。自动识别不该因为截图掉链子而失败。"""
    try:
        return dev.screenshot_png()
    except Exception:  # noqa: BLE001
        return b""


def _last_lockscreen_shot(events: list[dict]) -> bytes:
    """取本轮场景已经发过的最后一张「锁屏卡片」截图（base64 → bytes）。

    只接受**这台设备**的事件流（调用方传进来）：以前是筛全局 _events，
    多设备并发时会把别的设备的锁屏截图误当成自己的。

    为什么需要它：重要日卡片（生日策划案 / 纪念日 / 追星 / 重要日提醒）
    是**锁屏卡片**，场景在 `r.shot("锁屏卡片")` 拍完就立刻上滑解锁、
    回桌面，然后才调 `r.confirm()`。等我们自动识别时屏幕早就不在锁屏了，
    现截一张只会得到桌面。

    好在 `Runner.shot()` 把当时的 PNG 以 base64 发进了事件流，从事件流里
    取回来就是「卡片确实出现那一刻」的锁屏画面，比事后补截准得多。
    """
    import base64

    shots = [e for e in events
             if e.get("t") == "shot" and "锁屏" in (e.get("tag") or "")]
    if not shots:
        return b""
    try:
        return base64.b64decode(shots[-1].get("png_b64") or "")
    except Exception:  # noqa: BLE001
        return b""


def _current_scenario_id(serial: str) -> str:
    """某台设备当前正在跑（或刚跑完）的场景 id。"""
    with _lock:
        return str(_session(serial).run.get("scenario") or "")



def _ask_impl(serial: str, r, prompt: str, emit, ctrl) -> bool:
    """场景线程的前置询问回调：发 ask 事件给前端，阻塞等用户回答。

    用于触发前询问 OOBE 国家是否为中国等前置条件；选「否」时调用方据此中止。
    可被暂停/结束打断；120 秒无回应默认按「是」继续（兜底不卡死流程）。

    多设备并发下等待状态挂在**这台设备自己的 Session** 上：A 设备在等回答时
    点 B 设备的「是/否」不会串到 A 上。
    """
    sess = _session(serial)
    with _lock:
        sess.ask_state.update(pending=True, ok=None, prompt=prompt)
    sess.ask_evt.clear()
    emit({"t": "ask", "no": r._no, "prompt": prompt})
    deadline = time.time() + 120
    while time.time() < deadline:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if sess.ask_evt.wait(0.3):
            with _lock:
                ok = sess.ask_state["ok"]
                sess.ask_state["pending"] = False
            return bool(ok)
    with _lock:
        sess.ask_state["pending"] = False
    return True


def _module_takes(module, name: str) -> bool:
    """场景的 run() 是否自己认这个参数。

    main._run_scenario 会在把参数交给场景之前，先消费掉几个「框架级」参数
    （retry / locale / trigger_no / auto_retry …）。但有的场景自己就实现了
    同名参数，且语义更强（worship_mode 的 trigger_no 直接对应它自己的三条
    频控 ability，1/2/3 分别是 +0/+8/+38 天）。那种参数必须原样下传，否则
    框架一 pop，场景就退回默认值，用户在表单里选的东西静默失效。

    用 inspect 看签名而不是维护一个硬编码名单：新增场景时不需要同步改这里。
    """
    try:
        import inspect
        return name in inspect.signature(module.run).parameters
    except (AttributeError, TypeError, ValueError):
        return False


def _hour_can_shift_pm(sce: dict | None) -> bool:
    """这张卡的 hour 参数允许挪到下午吗（自动重试「挪时辰到 14:10」前问一句）。

    以前重试链里直接把 kwargs["hour"] 改成 14，前提是「只有重要日卡会走到
    这里」。但 freq_control.SCENARIO_FREQ 里还有 smart_traffic 这类带硬时间窗
    的卡：它的规则 2 时间窗是 00:00~11:59，run() 里 `if not (0 <= hour <= 11):
    raise UiError(...)`，注册表也把 hour 的 max 写死成 11。硬挪到 14 会让场景
    在参数校验阶段就抛异常，整轮从「重试失败」变成「error 中止」——比不挪更糟。

    判据只认注册表声明，不维护场景名单（和 _module_takes 一样，新增场景不必
    回来改这里）：number 型 hour 的 max < 14 就当它不接受下午；time 型没有上限，
    照旧允许；没声明 hour 的卡压根不会走到挪时辰那一段。
    """
    if not sce:
        return False
    for p in sce.get("params") or []:
        if str(p.get("key")) != "hour":
            continue
        if str(p.get("type")) == "number":
            try:
                return float(p.get("max")) >= 14
            except (TypeError, ValueError):
                return True
        return True
    return False


class _EmitLogger:
    """把 emit({"t":"log"}) 包成 log(msg)，给场景侧的收尾助手复用。

    scenario_power_outage.restore_region_after_run 等的第二个参数要的是
    「有 .log(msg) 的对象」（Runner 那样），而 main 这边只有 emit。包一层，
    调用点就不用写 lambda；同时实现 __call__，可调用也兼容纯 log 回调的写法。
    """

    def __init__(self, emit) -> None:
        self._emit = emit
        # 关键：_restore_region 读的是 r.log，不是调用 r(...)。少了这行会
        # 在真正还原之前就 AttributeError，等于还原整个没跑。
        self.log = self._log

    def _log(self, msg: str) -> None:
        try:
            self._emit({"t": "log", "no": 0, "msg": str(msg)})
        except Exception:  # noqa: BLE001 —— 日志失败不能影响收尾
            pass

    # locale_switch.switch_locale 这类收尾助手拿到的 r 会被同时当 Runner 用，
    # 它内部会调 r.step(...) / r.ok(...)。以前这里只实现了 log，于是
    # 「跑完自动还原系统语言」在第一次 step 就炸成 AttributeError，
    # 语言根本没切回去（实测踩过：手机停在 ar-EG，日志却写着「还原没成功」）。
    def step(self, msg: str) -> None:
        self._log(msg)

    def ok(self, msg: str) -> None:
        self._log(msg)

    def shot(self, name: str) -> None:
        pass

    def confirm(self) -> bool:
        return True

    def __call__(self, msg: str) -> None:
        self._log(msg)


def _locale_snapshot(serial: str, dev) -> str:
    """跑之前读一次设备语言并记到 Session 上，返回读到的值（可能是空串）。

    必须在 ensure_locale **之前**调：切完再读就是目标语言了，还原时会以为
    「本来就是阿语」，于是永远切不回中文。
    """
    before = ""
    try:
        before = locale_switch.read_locale(dev)
    except Exception:  # noqa: BLE001 —— 读不到就不记，收尾时也就不会乱切
        return ""
    if before:
        sess = _session(serial)
        # 只在「本轮之前没人记过」时记：上一轮如果被看门狗掐掉、没走到收尾，
        # 它留下的那份才是真正的原始语言。这里覆盖掉就会变成「还原成阿语」，
        # 等于永远切不回中文。
        if sess.locale_stash is None:
            sess.locale_stash = {"before": before, "at": time.time()}
    return before


def _restore_locale_after_run(serial: str, dev, r=None) -> dict | None:
    """把本轮切过的系统语言还原回去。幂等：没切过 / 已经还原过时返回 None。

    ⚠️ 自 2026-12-14 起**收尾不再自动调用它**（用户要求出卡后不要还原系统语言）：
    保留函数只为手工兜底与单测（tools/test_trip_frequency.py 会 patch 它）。

    只在「本轮真的切过语言」时才动手（locale_stash 由 _locale_snapshot 记、
    切成功后才有值），否则每轮收尾都白切一次语言 —— 切语言在部分机型会重启，
    那会把每张卡的收尾都拖长 1~2 分钟。
    """
    sess = _peek_session(serial)
    if sess is None:
        return None
    stash = sess.locale_stash
    if not stash:
        return None
    sess.locale_stash = None          # 先取走，避免重入
    before = str(stash.get("before") or "")
    out = None
    try:
        out = locale_switch.restore_locale(dev, before, r)
    except Exception as exc:  # noqa: BLE001 —— 收尾失败不能影响本次结果
        if r:
            r.log(f"提示：还原系统语言失败（{type(exc).__name__}: {exc}）")
    # 还原没成功就把快照放回去：否则下一轮会把「已经变成阿语的设备」记成原始
    # 语言，从此永远还原不回中文（而且下一轮还会以为「本来就是阿语、不用还原」）。
    if not (out and out.get("ok")):
        sess.locale_stash = stash
    return out


def _pause_sec(ctrl: dict, seconds: float) -> None:
    """可被「结束」打断的短等待。

    重试的几档里都要等 2~4 秒（launcher 重建小部件的时间）。直接 time.sleep
    会让用户在这几秒里点「结束」没反应 —— 那是假死感，体验上比等待本身更糟。
    这里按 0.2s 切片，一直盯着 ctrl["stop"]。
    """
    left = float(seconds or 0)
    while left > 0:
        if ctrl.get("stop"):
            raise ScenarioStopped("用户结束场景")
        step = min(0.2, left)
        time.sleep(step)
        left -= step


def _keep_time_after_run(result: dict, ran_ok: bool) -> bool:
    """跑完之后要不要把设备时间留在触发时刻（不恢复自动校时）。

    **只要这张卡真触发成功了就留**（手机上所有卡一视同仁）：卡能看见的前提
    就是「设备时间还在触发时刻」—— 收尾一恢复 auto_time=1，联网 NITZ 几秒内
    把时钟拉回真实时间，带存活期的卡（通用音乐卡 / 视频卡 置顶 15 分钟、
    存在 60 分钟）立刻过期从智慧建议里消失，重要日 / 节日这类按日期定的卡
    也会跟着错位，用户看到的就是「跑完了但没卡」。
    想校正时钟时点设备面板的「恢复自动校时」即可（POST /api/device/restore-time）。

    没出卡（confirmed_ok is False）或场景直接抛异常（ran_ok 为假）时照常恢复：
    把时钟白停在假日期上，只会让后面按真实日期算窗口的卡（航班/火车/节日）
    静默落空，一点收益都没有。
    """
    if not ran_ok or not isinstance(result, dict):
        return False
    # 没走自动识别的卡 confirmed_ok 是 None（不知道出没出卡），按成功算 ——
    # 与结算口径一致（见 sess.prev_run.update(ok=...)）。
    return result.get("confirmed_ok") is not False


def _run_scenario(serial: str, scenario_id: str, params: dict) -> None:
    """在某台设备上跑一个场景（线程体）。

    原来是纯全局的，现在所有状态都从这台设备的 Session 拿：两台机器同时跑，
    各自的进度、日志、暂停、结束、卡片识别互不影响。
    """
    sce = SCENARIOS_BY_ID.get(scenario_id)
    sess = _session(serial)
    emit = sess.emit
    ctrl = sess.ctrl
    with _lock:
        ctrl["owner"] = threading.get_ident()
        sess.confirm_state.update(pending=False, ok=None)
        # 自动识别回调要靠它查「这个场景该认哪几个文案」
        sess.run["scenario"] = scenario_id

    # 循环里会整体重新赋值；先在这里占位，收尾段（finally）要读它判断
    # 「这张卡到底出没出」（见 _keep_time_after_run）。
    result: dict = {}
    # 场景是否正常跑到收尾（没抛异常 / 没被结束）。默认 False：中途挂了就
    # 不能把设备时钟停在半路的假日期上，收尾段照常恢复自动校时。
    _run_ok = False

    # ── 看门狗：20 分钟后强杀场景，防止卡死后 409 死锁 ──
    _watchdog_fired = threading.Event()
    def _watchdog():
        if _watchdog_fired.is_set():
            return
        _watchdog_fired.set()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False,
                            error=f"场景运行超过 {SCENARIO_MAX_SEC // 60} 分钟，看门狗强制结束",
                            finished_at=time.time())
        emit({"t": "error", "msg": f"场景 {scenario_id} 超时被看门狗终止"})
        traceback.print_stack()
    _wd_timer = threading.Timer(SCENARIO_MAX_SEC, _watchdog)
    _wd_timer.daemon = True
    _wd_timer.start()

    def _reset_watchdog():
        nonlocal _wd_timer
        _wd_timer.cancel()
        _wd_timer = threading.Timer(SCENARIO_MAX_SEC, _watchdog)
        _wd_timer.daemon = True
        _wd_timer.start()

    _preserve_trip = False
    try:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if sce is None:
            raise ValueError(f"未知场景 {scenario_id!r}")
        kwargs = dict(params)
        if scenario_id in _RULE_CONTROLLED_SCENARIOS:
            # 听书模块依据规则 21/22 自行顺延，框架不能再跳日或刷新桌面。
            kwargs.pop("trigger_no", None)
            kwargs["auto_retry"] = "0"
        import trip_environment
        _preserve_trip = trip_environment.preserves_sms_frequency(scenario_id, kwargs)
        import train_quota
        _check_train_quota = train_quota.applies(scenario_id, kwargs)
        train_departure = _check_train_quota and scenario_id == "train_first_show"
        if _preserve_trip and scenario_id == "flight_reminder":
            kwargs["mode"] = "sms"  # 旧前端残留 auto 也不能回退直投。
        # retry 是「重新触发」开关，只在这里消费，不往下传给场景 run()。
        # 表单给过来的是字符串，bool("0") 是 True，必须按字面值判。
        is_retry = str(kwargs.pop("retry", "") or "").strip().lower() in (
            "1", "true", "yes", "on")
        # 触发语言只在这里消费（切系统语言 + 可能重启），不下传给场景 run()。
        # 空值表示「不切语言，用手机当前语言」，这是老调用方的行为，保持不变。
        want_locale = str(kwargs.pop("locale", "") or "").strip()
        # ── 频控兜底的两个参数：只在这里消费，同样不下传给场景 run() ──
        #
        # trigger_no = 第几次触发。频控计数（ability 21/22/35/43）存在设备里，
        # 同一张卡一个周期只投一次，而这个「已经用过一次」的状态用户看不见也
        # 清不掉。选「第 2 次」的含义就是：假定这个周期已经用过一次，开局先把
        # 设备日期推过一个周期，让场景算出来的目标日直接落到下一个窗口里。
        # 这样用户不必等到下个月，也不必手工拨手机时间。
        #
        # auto_retry = 没出卡时是否自动顺延 + 清桌面再跑。以前这一步是弹窗问
        # 用户「要不要下个月再试」，等于把重试交回给人；现在默认自动做完，
        # 用户点「一键运行」就得到最终结果（成功，或者带原因的失败）。
        #
        # 但有的场景自己就实现了 trigger_no（目前只有 worship_mode：1=当天、
        # 2=+8 天、3=+38 天、0=自动，每条都对应它自己的三条频控 ability）。
        # 那种情况必须原样下传、由场景自己算顺延，否则这里会把它 pop 掉，
        # 场景退回默认值，用户选的「第 3 次」静默失效。
        native_trigger = sce is not None and _module_takes(sce["module"], "trigger_no")
        default_trigger = "0" if scenario_id == "visha_music_suggest" else "1"
        raw_trigger = str(kwargs.get("trigger_no", default_trigger) or default_trigger).strip()
        try:
            trigger_no = int(float(raw_trigger))
        except (TypeError, ValueError):
            trigger_no = 1
        if not native_trigger:
            kwargs.pop("trigger_no", None)
        else:
            # 场景自己管顺延，这里不能再推一次设备日期（会叠加成双倍顺延）
            trigger_no = 1
        _auto_raw = kwargs.pop("auto_retry", None)
        if scenario_id == "visha_music_suggest":
            # 固定从当天开始。默认仅确认满额才顺延，调用方可要求只测当天。
            trigger_no = 1
            auto_retry = str(_auto_raw).strip().lower() not in ("0", "false", "no", "off")
        else:
            auto_retry = str("1" if _auto_raw is None else _auto_raw or "").strip().lower() in (
                "1", "true", "yes", "on")
        if trigger_no == 0:
            # 「自动」挡：不知道这是第几次，所以开局不动时间，让后端在没出卡时
            # 自己按阶梯顺延。它等价于「第 1 次触发 + 必须自动重试」。
            trigger_no = 1
            auto_retry = True
        freq = freq_control.freq_of(scenario_id)
        if scenario_id == "smart_traffic":
            # 由场景核实 10058 当日额度；旧收藏的次数和通用重试不能提前跳日。
            trigger_no, auto_retry = 1, False
        if _preserve_trip:
            trigger_no, auto_retry, freq = 1, False, None
            note = ("短信触发：检查共享额度，满额时查找下一天的班次"
                    if _check_train_quota else "短信触发：保留缓存、展示状态与当前测试日")
            emit({"t": "log", "no": 0, "msg": note})
        # freq 为 None 的卡片（节日卡）没有可顺延的周期：既不支持「第 N 次」，
        # 也不自动重试 —— 它们的日期是联网拉来的节日窗口，推走就彻底不匹配了。
        max_attempts = 1 if (freq is None or not auto_retry) else max(1, int(freq[2]))
        if scenario_id == "visha_music_suggest":
            kwargs["retry_interval"] = auto_retry
        kwargs["control"] = ctrl
        if scenario_id == "transsion_work":
            kwargs["reset_watchdog"] = _reset_watchdog
        # 闭包把「这台设备」焊死：场景侧签名一个字都不用改
        kwargs["confirm_fn"] = (
            lambda r, _d=serial, _s=scenario_id: _confirm_impl(
                _session(_d).dev, _s, r, emit, ctrl))
        kwargs["ask_fn"] = (
            lambda r, p, _d=serial: _ask_impl(_d, r, p, emit, ctrl))
        dev = get_device(serial)
        # 把「暂停/结束」闸门挂到设备句柄上：长等待/动作前实时响应，
        # 而不是等步骤边界才生效（用户点了暂停但手机还在动的那种假死感）。
        dev.control = ctrl
        if scenario_id == "smart_traffic":
            # 在切语言、跳日及清缓存前排除不支持天气注入的设备。
            scenario_smart_traffic.weather_access(dev, scenario_birthday.Runner(dev, emit=emit, control=ctrl))
        import trip_environment
        if trip_environment.is_trip_scenario(scenario_id):
            from sms_mock import require_root
            require_root(dev)
        if want_locale:
            _label = locale_kit.label_for_locale(want_locale)
            _norm = locale_kit.normalize_locale(want_locale)
            _shown = _label if _label.replace("-", "").lower() == _norm.replace("-", "").lower() \
                else f"{_label}（{_norm}）"
            emit({"t": "log", "no": 0, "msg": f"触发语言：{_shown}"})
            # 先记下跑之前的真实语言，切完再读就是目标语言了，还原时会以为
            # 「本来就是阿语」→ 永远切不回中文（这个顺序不能反）。
            _loc_at = time.time()
            _loc_before = _locale_snapshot(serial, dev)
            # 用真实 Runner 承载语言切换的日志/步骤事件，前端进度条能看见这一段；
            # 重启后 adb transport 会换掉，所以下面重新取一次设备句柄。
            _switched = locale_switch.ensure_locale(
                dev, want_locale,
                scenario_birthday.Runner(dev, emit=emit, control=ctrl),
                timeout=240.0)
            dev = get_device(serial)
            dev.control = ctrl
            if _switched:
                emit({"t": "log", "no": 0,
                      "msg": f"跑完不再自动还原系统语言：手机会一直停在"
                             f"{locale_kit.label_for_locale(want_locale) or want_locale}"
                             f"（跑之前是 {locale_kit.label_for_locale(_loc_before) if _loc_before else '中文'}）"
                             "；想切回去点设备面板的「恢复系统语言」"})
            else:
                # 没切成两种可能：
                #   a) 上一轮被看门狗掐掉、手机还停在别的语言上 —— 那份旧快照
                #      必须留着，收尾时要按它还原（不能覆盖，也不能清）；
                #   b) 这轮选的正是手机当前语言（例如中文机选中文）—— 什么都没
                #      变，把这轮刚记的快照丢掉，免得收尾白读一次 / 白打一行
                #      「不用还原」。
                _stash = _session(serial).locale_stash or {}
                if float(_stash.get("at") or 0) >= _loc_at - 0.001:
                    _session(serial).locale_stash = None
        quota_params = {}
        if _check_train_quota and scenario_id == "train_gate":
            quota_params = train_quota.prepare_run(
                dev, scenario_id, kwargs, lambda msg: emit({"t": "log", "no": 0, "msg": msg}), ctrl)
            if quota_params:
                emit({"t": "log", "no": 0,
                      "msg": f"手机已切换到 {quota_params['travel_date']}",
                      "train_rollover_date": quota_params["travel_date"],
                      "requested_travel_date": kwargs.get("travel_date", "")})
            kwargs.update(quota_params)
        # 上一次同一场景以「未触发 / 报错」收尾 → 这次也算重试，照样先清缓存。
        # 但总结类卡片（monthly/yearly summary，sce["no_cache_clear"]）例外：
        # 它们靠系统定时 + 云端下发渲染，而 pm clear launcher3 会把智慧建议小部件
        # 整个删掉 —— 上一轮失败后再来一次 pre-clear，等于开局就把小部件清空，
        # 后面无论等多久都读不到卡片（实测踩过：第 1 轮后每轮都是空小部件）。
        with _lock:
            prev_failed = (sess.prev_run["id"] == scenario_id
                           and not sess.prev_run["ok"])
        no_cache_clear = bool(sce.get("no_cache_clear")) or _preserve_trip
        if is_retry or prev_failed:
            why = "点了重新触发" if is_retry else "上次没触发成功"
            if no_cache_clear:
                emit({"t": "log", "no": 0,
                      "msg": f"重新触发（{why}）：保留缓存与频控状态，直接执行，不重启桌面"})
            else:
                # 这一支在「上次没触发成功」时会自动触发。以前它清 atomiccore，
                # 后来退成清 launcher3 —— 两种都会把智慧建议小部件打坏（前者
                # cardsCount 归零，后者退化成 2x2 图标格），只能重启手机恢复，
                # 于是「一次失败之后连着几轮全失败」。现在只重启桌面进程：
                # 小部件布局保留，视图重建，卡还能正常渲染。
                emit({"t": "log", "no": 0,
                      "msg": f"重新触发（{why}）：先重启桌面进程刷新小部件"
                             f"（保留布局，不动原子服务）"})
                dev.log = lambda m: emit({"t": "log", "no": 0, "msg": m})
                freq_control.apply_clear(dev, "launcher", log=dev.log)
        # 「第 N 次触发」：开局先把设备日期推过 N-1 个频控周期。
        # 放在 locale 切换和 pre-clear 之后 —— 那两步会重启设备 / 重建小部件，
        # 先把时间推好再去折腾它们，推过的日期会被重启后的校时抹回去。
        if freq is not None and trigger_no >= 2:
            _unit0, _step0, _ = freq
            _jump = _step0 * (trigger_no - 1)
            emit({"t": "log", "no": 0,
                  "msg": f"按「第 {trigger_no} 次触发」起跑：先把设备日期顺延 "
                         f"{freq_control.unit_label(_unit0, _jump)}"
                         f"（等价于这个周期已经用过 {trigger_no - 1} 次）"})
            freq_control.advance(
                dev, _unit0, _jump,
                log=lambda m: emit({"t": "log", "no": 0, "msg": m}))
            _pause_sec(ctrl, 1.0)

        # ── 执行 + 自动重试 ────────────────────────────────────────────
        # 每一轮都完整重跑场景（种事件 → 设时间 → 息屏 → 解锁 → 自动识别），
        # 失败就按 freq_control.RETRY_LADDER 换一档再试：
        #   第 2 次：不顺延，只重新触发一次（很多失败是渲染慢，不是频控）
        #   第 3 次：顺延一个频控周期 + 重启桌面进程
        #   第 4 次：再顺延一个周期（上一次可能撞上早安卡独占的曝光窗口）
        # **绝不 pm clear 任何包**：清 atomiccore 会让 cardsCount 归零；清
        # launcher3 会让智慧建议小部件退化成 2x2 图标格。两者都只能重启手机
        # 恢复（实测见 freq_control 模块注释）。「刷新桌面」只重启进程。
        attempt = 0
        shifted = daily_shifts = 0
        important_refreshed = False
        last_reason = ""
        last_reason_text = ""
        while True:
            attempt += 1
            if attempt > 1:
                # 看门狗按「一轮」计时，不是按「整个重试链」：否则第二轮刚开跑
                # 就被上一轮残留的 40 分钟计时器杀掉。每轮重挂一次。
                _reset_watchdog()
                # 按上一次的原因挑档位：已经判明是频控就跳掉「原地重来」那一档
                # （原因没变，原地再来一次结果也不会变），直接顺延时间。
                rung = freq_control.rung_for(attempt - daily_shifts - 2, last_reason)
                daily = last_reason == "daily_quota"
                if last_reason == "important_mismatch" and not important_refreshed:
                    runner = scenario_birthday.Runner(dev, emit, control=ctrl)
                    runner.check()
                    scenario_birthday.refresh_important_config(dev, runner)
                    important_refreshed = True
                    rung = {"shift": False, "clear": "none", "settle": 1,
                            "why": "按校时后的日期重新触发重要日卡片"}
                if daily:
                    rung = {"shift": True, "clear": "none", "settle": 1,
                            "why": "当日额度已满，保留缓存并切到下一天重试"}
                if (scenario_id in ("storage_saving_img", "storage_saving_video")
                        and last_reason == "freq_quota"):
                    rung = {"shift": True, "clear": "none", "settle": 1,
                            "why": "存储卡频控达上限，保留 PhoneMaster 状态顺延 7 天重试"}
                    # 重试必须保留 PhoneMaster 的频控 sp；否则 reset_freq=1 会
                    # pm clear，看似成功实际清掉了被测的频控状态。
                    kwargs["reset_freq"] = 0
                emit({"t": "log", "no": 0,
                      "msg": f"第 {attempt} 次尝试：{rung['why']}"
                             + (f"（上次没出卡的原因：{last_reason_text}）"
                                if last_reason_text else "")})
                # 小部件被别的卡占着（早安卡 / 使用引导 / 新闻晨报）时，只顺延
                # 日期是徒劳的 —— 场景每次都会把时间设回同一个时辰，还是上午。
                # 必须把场景自己的时辰参数挪到下午才轮得到重要日卡（实测把
                # greeting 放到 14:10 一次就出卡）。
                if last_reason in ("morning_window", "slot_occupied") and "hour" in kwargs:
                    _old = f"{kwargs.get('hour')}:{kwargs.get('minute')}"
                    try:
                        _h = int(float(kwargs.get("hour")))
                    except (TypeError, ValueError):
                        _h = 0
                    # 挪之前先问注册表：这张卡的 hour 允许到下午吗？
                    # smart_traffic 的规则 2 时间窗是 00:00~11:59，run() 里
                    # 硬校验 hour<=11，注册表也写死 max=11。硬挪到 14:10 会让
                    # 它直接 raise UiError，整轮从「重试失败」变成「异常中止」
                    # —— 比不挪更糟。所以按声明判断，不维护场景名单。
                    if not _hour_can_shift_pm(sce):
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，但这张卡的时辰 "
                                     f"{_old} 有硬上限（挪到下午会被场景直接拒掉），"
                                     "这一轮只换日期/重触发，不改时辰"})
                    elif _h < 14:
                        kwargs["hour"] = 14
                        kwargs["minute"] = 10
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，这次把目标时辰从 "
                                     f"{_old} 挪到 14:10 再触发"})
                    else:
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，但目标时辰已经是 "
                                     f"{_old}（下午），不再挪时辰，直接换日期/重触发"})
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                freq_control.apply_clear(
                    dev, str(rung.get("clear") or "none"),
                    log=lambda m: emit({"t": "log", "no": 0, "msg": m}))
                if daily:
                    if train_departure:
                        before = scenario_birthday.device_date(dev)
                    if not freq_control.advance(dev, "day", 1,
                            log=lambda m: emit({"t": "log", "no": 0, "msg": m})):
                        raise UiError("无法将设备时间切到下一天，已停止重试")
                    daily_shifts += 1
                    if train_departure:
                        after = scenario_birthday.device_date(dev)
                        if (after - before).days != 1:
                            raise UiError(f"手机日期未按预期顺延一天（{before} → {after}）")
                        day = after.isoformat()
                        emit({"t": "log", "no": 0, "msg": f"已切到 {day}，重新查询火车班次",
                              "train_rollover_date": day,
                              "requested_travel_date": kwargs.get("travel_date", "")})
                        kwargs["travel_date"] = day
                    if scenario_id == "boomplay_recent_music":
                        kwargs["gap"] = "skip"  # 已顺延一天，不再叠加场景的跳时
                elif rung.get("shift") and freq is not None:
                    if freq_control.advance(dev, freq[0], freq[1],
                            log=lambda m: emit({"t": "log", "no": 0, "msg": m})):
                        shifted += freq[1]
                _pause_sec(ctrl, float(rung.get("settle") or 0))
            with _lock:
                # 每轮开跑前清空：否则上一轮的 ok=True 会让本轮失败被当成成功。
                sess.confirm_state.update(ok=None, reason="", reason_text="")
            try:
                # 火车出发提醒每轮都核对额度。预检满额与下发时被拦截共用逐日重试。
                if train_departure:
                    train_quota.prepare_run(dev, scenario_id, kwargs,
                        lambda msg: emit({"t": "log", "no": 0, "msg": msg}), ctrl)
                result = sce["module"].run(dev, emit=emit, **kwargs)
            except UiError as exc:
                if isinstance(exc, scenario_storage_saving.StorageFreqLimited):
                    reason = "freq_quota"
                elif isinstance(exc, DailyQuotaFull):
                    reason = "daily_quota"
                else:
                    raise
                with _lock:
                    sess.confirm_state.update(ok=False, reason=reason, reason_text=str(exc))
                result = {"ok": False, "summary": str(exc), "freq_blocked": str(exc)}
            with _lock:
                _ok = sess.confirm_state["ok"]
                last_reason = str(sess.confirm_state.get("reason") or "")
                last_reason_text = str(sess.confirm_state.get("reason_text") or "")
            # ok 是 None 表示这个场景根本没走自动识别（例如图像卡没登记文案），
            # 这种情况重试也没意义 —— 按成功结算，保持老行为。
            if _ok is not False:
                break
            if ctrl["stop"]:
                raise ScenarioStopped("用户结束场景")
            if last_reason == "daily_quota":
                continue
            if scenario_id == "visha_music_suggest":
                break
            if attempt - daily_shifts >= max_attempts:
                emit({"t": "log", "no": 0,
                      "msg": f"已经试了 {attempt} 次都没出卡，不再重试。"
                             f"原因：{last_reason_text or '未知'}"})
                break
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        _wd_timer.cancel()
        _watchdog_fired.set()
        # 到这里说明场景本身跑通了（下不下卡另说，看 confirmed_ok）。
        _run_ok = True
        # 场景中途是否有过卡片确认（ok=True/False）；没有则为 None
        with _lock:
            result["confirmed_ok"] = sess.confirm_state["ok"]
            if attempt > 1:
                result["retry_rounds"] = attempt - 1
            if shifted:
                result["shifted"] = shifted
                result["shift_unit"] = freq[0] if freq else "day"
            elif daily_shifts:
                result.update(shifted=daily_shifts, shift_unit="day")
            elif quota_params:
                result["shifted"] = 1
                result["shift_unit"] = "day"
            if result["confirmed_ok"] is False:
                result["reason"] = last_reason
                result["reason_text"] = last_reason_text
                _tip = freq_control.unit_label(
                    freq[0] if freq else "day", freq[1] if freq else 1)
                result["summary"] = (
                    f"试了 {attempt} 次都没出卡（{last_reason_text or '原因未知'}）。"
                    + ("这张卡没有自动重试。" if max_attempts <= 1
                       else f"可以把「第几次触发」调到下一次，或隔 {_tip}再试。"))
            sess.prev_run.update(id=scenario_id,
                                 ok=(result["confirmed_ok"] is not False))
            sess.run.update(running=False, result=result, error=None,
                            finished_at=time.time())
        # 出卡成功、且设备时钟确实被钉在了触发时刻（auto_time 已关）时，收尾不会
        # 恢复自动校时（见 _keep_time_after_run），把停住的时钟写进 result 让前端
        # 结果文案能直接说出来。大多数卡压根不碰系统时间、auto_time 一直开着，
        # 那种情况没有「停住的时刻」可报，留空让前端略过。
        if _keep_time_after_run(result, True):
            try:
                if fast_clock.read_auto_time(dev) == "0":
                    result["kept_clock"] = fast_clock.read_clock_text(dev) or ""
            except Exception:  # noqa: BLE001
                result["kept_clock"] = ""
        emit({"t": "done", "result": result})
    except ScenarioStopped as exc:
        _wd_timer.cancel()
        _watchdog_fired.set()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False, error=str(exc), finished_at=time.time())
        emit({"t": "error", "msg": str(exc)})
    except Exception as exc:
        _wd_timer.cancel()
        _watchdog_fired.set()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False, error=str(exc), finished_at=time.time())
        # 只留 str(exc) 会把真正的出错位置弄丢，排障全靠猜；
        # 这里把完整 traceback 打到 stderr（服务日志里能看）并落盘。
        app_log.exception(f"scenario {scenario_id}", serial=serial)
        traceback.print_exc()
        emit({"t": "error", "msg": f"{type(exc).__name__}: {exc}"})
    finally:
        # 运行一结束（不管成败）就把闸门摘掉：它只在运行期间有意义，
        # 留着的话下一次 /api/status 的电量/截图探测会被 _ctl_gate 堵住。
        # 只在「没有新运行顶上」时摘：看门狗杀掉旧线程后用户马上又点运行，
        # 旧线程的 finally 不能把新一轮的闸门也清了。
        s = _peek_session(serial)
        if s is not None:
            try:
                run_history.record_run(serial, s.snapshot(), SCENARIOS)
            except Exception:
                traceback.print_exc()
        if s is not None and s.dev is not None and not s.run["running"]:
            s.dev.control = None
            # 停电三张卡的真实链路会把设备时区改成 Africa/Nairobi、OOBE 国家改成
            # KE（scenario_power_outage._set_timezone）。场景自己会在 finally 里还原，
            # 但被看门狗掐掉 / 场景中途写代码漏了就不会。这里再兜一次：幂等，
            # 没碰过时区时直接返回 None、不产生日志。
            try:
                scenario_power_outage.restore_region_after_run(
                    s.dev,
                    _EmitLogger(emit),
                    None,
                )
            except Exception as exc:  # noqa: BLE001
                emit({"t": "log", "no": 0,
                      "msg": f"还原设备时区/国家失败（不影响本次结果）："
                             f"{type(exc).__name__}: {exc}"})
            # 收尾是否把「自动设置时间」恢复成开，只看这张卡到底出没出
            # （见 _keep_time_after_run）：出卡成功就把时钟留在触发时刻，
            # 恢复的话联网 NITZ 几秒内拉回真实时间，卡当场就过期 / 错位了。
            # 没出卡、场景抛异常、被停止时照常恢复 —— 把时钟白停在假日期上
            # 只会让后面按真实日期算窗口的卡（航班/火车/节日）静默落空。
            _keep = (_preserve_trip or scenario_id in _RULE_CONTROLLED_SCENARIOS
                     or _keep_time_after_run(result, _run_ok))
            if _keep:
                # 只有「这张卡确实把 auto_time 关掉、把时钟拨到触发时刻」才谈得上
                # 保留；大多数卡（路况、快递、闹钟提示…）压根不碰系统时间，
                # auto_time 一直是 1，这时候什么都不用说，也别谎报「停在某时刻」。
                try:
                    _pinned = fast_clock.read_auto_time(s.dev) == "0"
                except Exception:  # noqa: BLE001
                    _pinned = False
                if _pinned:
                    emit({"t": "log", "no": 0,
                          "msg": ("规则卡验证保留当前系统时间，避免迟到的卡片过期：" if scenario_id in _RULE_CONTROLLED_SCENARIOS
                                  else "短信频控验证，保留当前系统时间：" if _preserve_trip else "出卡成功，先不恢复系统时间：") +
                                 f"设备时间仍停在 {fast_clock.read_clock_text(s.dev) or '触发时刻'}，"
                                 "看完卡再点设备面板的「恢复自动校时」（不点也会一直停在这里）"})
            else:
                try:
                    _r = fast_clock.restore_auto_time(s.dev)
                    _tz_note = ("、自动设置时区也恢复成开了"
                                if str(_r.get("time_zone_before") or "") == "0" else "")
                    if _r.get("ok"):
                        emit({"t": "log", "no": 0,
                              "msg": f"已恢复设备自动校时（auto_time=1{_tz_note}），"
                                     f"当前系统时间 {_r.get('clock') or '未知'}"})
                    else:
                        emit({"t": "log", "no": 0,
                              "msg": f"提示：设备自动设置时间仍是关闭状态"
                                     f"（auto_time 读回 {_r.get('after') or '空'}），"
                                     "可点设备面板的「恢复自动校时」手动恢复"})
                except Exception as exc:  # noqa: BLE001
                    emit({"t": "log", "no": 0,
                          "msg": f"恢复自动校时失败（不影响本次结果）："
                                 f"{type(exc).__name__}: {exc}"})
            # 触发语言不再自动还原（2026-12-14 起按需求取消）：收尾只清掉快照，
            # 手机会一直停在触发语言；想切回去点设备面板的「恢复系统语言」。
            try:
                if s.locale_stash:
                    _before = str(s.locale_stash.get("before") or "")
                    s.locale_stash = None
                    emit({"t": "log", "no": 0,
                          "msg": f"按要求不自动还原系统语言：手机仍停在触发语言（跑之前是 "
                                 f"{locale_kit.label_for_locale(_before) if _before else '未知'}）"
                                 "；想切回去点设备面板的「恢复系统语言」"})
            except Exception as exc:  # noqa: BLE001
                emit({"t": "log", "no": 0,
                      "msg": f"记录系统语言状态失败（不影响本次结果）："
                             f"{type(exc).__name__}: {exc}"})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 的 SO_REUSEADDR 允许两个实例同时监听同一地址，前端可能打到旧代码。
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        """浏览器关标签页时的 ConnectionAborted/BrokenPipe 不是错误，别刷屏。"""
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, BrokenPipeError, ConnectionAbortedError)):
            return
        app_log.exception("http handler", client=str(client_address))
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PhoneRemote/1.0"

    def log_message(self, fmt, *args):
        # 以前整条 pass 掉，出问题后没有任何请求记录可查。现在落盘，但轮询接口
        # （/api/status、/api/events…）每秒都在打，只在出错时才记。
        try:
            code = int(args[1]) if len(args) > 1 else 0
        except (TypeError, ValueError):
            code = 0
        app_log.http(self.path, code, args[2] if len(args) > 2 else "")

    # ---------- 工具 ----------
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, "application/json; charset=utf-8", body)

    def _bytes(self, data: bytes, mime: str, code=200, cache=False, cache_control=""):
        self._send(code, mime, data, cache, cache_control)

    def _send(self, code, mime, body, cache=False, cache_control=""):
        try:
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            if cache_control:
                # 缩略图例外：文件名里带内容指纹（源图一改就换名），
                # 所以可以放心让浏览器长期缓存 —— 滚动时不再重复下载。
                self.send_header("Cache-Control", cache_control)
            elif not cache:
                # 静态页完全不缓存：改前端代码后刷新即生效，
                # 也避免页面还拿着旧的 app.js 跑（老 JS 不会带 retry=1）
                self.send_header("Cache-Control", "no-store, must-revalidate")
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, BrokenPipeError, ConnectionAbortedError):
            pass  # 客户端提前断开，忽略

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    # ---------- GET ----------
    def do_GET(self):
        # 兜住一切异常：以前 handler 里一旦抛错，连接会被直接掐断，
        # 前端只看到 RemoteDisconnected，真正的原因全丢。现在统一回 JSON 500。
        try:
            self._route_get()
        except Exception as exc:  # noqa: BLE001
            app_log.exception("GET " + self.path)
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _route_get(self):
        url = urlparse(self.path)
        path = url.path
        q = parse_qs(url.query)
        serial = (q.get("serial", [""])[0] or "").strip()
        # 缩略图宽度：场景中心 30px / 最近栏 38px / 舞台卡 62px，按 2 倍屏给够
        # 没带 ?w= 就是 0 = 要原图（灯箱走这条），带了一律夹到合法区间
        raw_w = (q.get("w", [""])[0] or "").strip()
        thumb_w = 0
        if raw_w or "w" in q:
            try:
                thumb_w = card_thumbs.clamp_width(int(raw_w or card_thumbs.DEFAULT_WIDTH))
            except ValueError:
                thumb_w = card_thumbs.DEFAULT_WIDTH
        if path == "/api/status":
            return self._status()
        if path == "/api/version":
            if not runtime_paths.is_frozen():
                # 源码版长期运行时，版本文件可能已被更新；不要返回 import 时的旧值。
                import importlib
                importlib.reload(app_version)
            return self._json({"version": app_version.VERSION,
                               "runtime_version": _START_VERSION,
                               "frozen": runtime_paths.is_frozen(),
                               "install_root": str(updater.install_root())})
        if path == "/api/update/check":
            return self._json(github_update.check((q.get("source", ["github"])[0] or "github").strip()))
        if path == "/api/update/status":
            return self._json(updater.snapshot())
        if path == "/api/health":
            # scenario 只在真正跑着的时候才回填：run["scenario"] 跑完不清，
            # 直接把原值返回会让「场景是否收尾」的判断永远为假。
            _cur = ""
            for _s in _all_sessions():
                if _s.run["running"]:
                    _cur = str(_s.run["scenario"] or "")
                    break
            return self._json({"ok": True, "uptime": time.time() - _START_TIME,
                               "scenario": _cur, "running": _running_serials()})
        if path == "/api/scenarios":
            return self._json({"scenarios": _scenarios_json()})
        if path == "/api/run-history":
            return self._json({"records": run_history.list_records()})
        if path == "/api/events":
            return self._events_after(q.get("after", ["0"])[0], serial)
        if path == "/api/screenshot":
            return self._screenshot(serial)
        if path == "/api/cards":
            return self._json({"cards": card_gallery.list_all(),
                               "bySerial": card_gallery.list_by_serial()})
        if path.startswith("/api/cards/"):
            return self._card_image(path[len("/api/cards/"):], serial, thumb_w)
        if path.startswith("/cards/") and ".." not in path:
            # 前端素材图（web/cards/*.png）带 ?w= 时同样走缩略图派生。
            # 注意这是**静态文件路由**，跟上面按场景 id 取实拍图的那条是两回事：
            # 静态素材随仓库走（换机器 / 清缓存都还在），实拍图只在本机状态目录。
            if q.get("w"):
                name = path.lstrip("/")
                if ".." not in name and (WEB / name).is_file():
                    return self._static_thumb(name, thumb_w)
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.startswith("/") and ".." not in path:
            name = path.lstrip("/")
            if (WEB / name).is_file():
                return self._static(name)
        self._json({"error": "not found"}, 404)

    def _card_image(self, rest: str, serial: str = "", width: int = 0):
        """按场景 id 取卡片截图（自动识别时存下来的那张）。

        多设备下同一张卡在不同手机上各有一张实拍图，所以两种写法都认：
        /api/cards/<scenario_id>.png?serial=<串号> 或
        /api/cards/<scenario_id>@<串号>.png。
        不带串号就取这张卡最新的一张（老前端的调用方式，行为保持不变）。
        ?ts= 是前端加的时间戳，服务端不看它。

        **?w=<像素宽>**（=缩略图）：把原图缩成那一档再看，参数和宽高一起进
        URL —— 所以它自然就是缓存 key，同名同宽永远是同一张图。
        缩略图给强缓存：滚动时同一个 URL 不会重复下载；原图上一次跑场景就
        覆盖成新图，仍旧 no-store，不会让灯箱看到上一轮的旧卡。
        """
        sid = rest[:-4] if rest.endswith(".png") else rest
        if not sid or ".." in sid or "/" in sid or "\\" in sid:
            return self._json({"error": "bad id"}, 400)
        # ?w= 只给缩略图用：场景中心一份 30px 的小图，没必要把 2MB 的实拍图搬下来
        if width:
            thumb = card_thumbs.thumb(card_gallery.find_png(sid, serial=serial or None), width)
            if thumb is not None:
                data, etag = thumb
                return self._bytes(data, "image/webp",
                                   cache_control='public, max-age=31536000, immutable')
        png = card_gallery.read_png(sid, serial=serial or None)
        if png is None:
            return self._json({"error": "not found"}, 404)
        # 卡片图按 id 覆盖写（同一场景重跑就换一张），所以不能让浏览器缓存：
        # 前端每次带 ?ts=，但 no-store 更保险，也省得记 URL 版本。
        self._bytes(png, "image/png")

    def _static(self, name: str):
        try:
            data = (WEB / name).read_bytes()
        except OSError:
            return self._json({"error": "not found"}, 404)
        self._bytes(data, MIME.get(Path(name).suffix, "application/octet-stream"))

    def _static_thumb(self, name: str, width: int):
        """静态素材图的缩略图版本（web/cards/*.png + ?w=）。

        缩不出来就原样退回原图 —— 缩略图是优化，不该变成「能不能看」的问题。
        """
        src = WEB / name
        thumb = card_thumbs.thumb(src, width)
        if thumb is not None:
            data, _etag = thumb
            return self._bytes(data, "image/webp",
                               cache_control="public, max-age=31536000, immutable")
        self._static(name)

    def _status(self):
        """状态总览。

        老字段（connected / serial / model / run / country / root / fans /
        modelInfo …）描述的都是「当前正在看的那台」，行为完全不变，老前端
        照旧能用。多设备新增三样：

        * runs    —— 每个串号一份运行快照（谁在跑、跑的是哪张、暂停没）；
        * caps    —— 每个串号一份「能跑哪些卡」的能力快照（国家 / root /
                     FANS / 型号），前端据此给每台设备分别置灰「一键运行」；
        * targets —— 每个串号当前的 adb 状态（device / offline / unauthorized）。

        三者都只对在线设备求值；正在跑场景的设备直接复用上次的能力快照，
        不去打扰它（root / fans / modelInfo 各自都要一次 adb shell）。
        """
        global _last_devs_seen
        info = {"connected": False, "scrcpy": _find_scrcpy_async()}
        devs = _adb_devs()   # 实时列表，前端每 3~5 秒拉一次，插线/换机自动识别
        if not devs and time.time() - _last_devs_seen < 60:
            # 插第二台（尤其同型号）时 adb 会把 transport 全部重注册一遍，这一瞬
            # device_list() 可能返回空。空列表会把整页翻成「未检测到设备」、
            # 截图接口同时开始 500，用户看到的就是「识别不到 + 报错」。
            # 只在「刚才还有设备」的 60 秒内补采一次（正常插拔/重注册窗口），
            # 真正没插手机的用户不会因此每次轮询都白等。
            time.sleep(0.25)
            devs = _adb_devs()
        if devs:
            _last_devs_seen = time.time()
        good = [s for s, st in devs if st == "device"]
        info["devices"] = _device_entries(devs)
        info["selected"] = _selected
        info["targets"] = {s: st for s, st in devs}

        # 每台一份运行快照：两台同时跑时前端靠它分别渲染各自的进度。
        runs: dict[str, dict] = {}
        for sess in _all_sessions():
            runs[sess.serial] = sess.snapshot()
        for s in good:
            runs.setdefault(s, _session(s).snapshot())
        info["runs"] = runs
        info["running"] = _running_serials()

        # 老前端的单一 run：给「当前查看的那台」；它没在跑就退回任意在跑的。
        cur = _selected if (_selected and _selected in good) else (good[0] if good else "")
        # selected 报「当前正在看的那台」，不是裸 _selected：单机、没人显式挑过机器
        # 时 _selected 是 None，前端拿去当「正在看的机器」就是 null，「一键运行」会
        # 误报「没有在线设备」——明明状态栏都认出机型了。跟下面 view_run 用同一个 cur。
        info["selected"] = cur or None
        view_run = _session(cur).full_run()
        if not view_run["running"]:
            for sess in _all_sessions():
                if sess.run["running"]:
                    view_run = sess.full_run()
                    break
        info["run"] = view_run
        # 已采集到的卡片索引：前端左侧每张卡片据此显示「实拍图」缩略图。
        # 单独一个 /api/cards 也有，但这条和状态同发，首屏就能拿到，省一次请求。
        # cards 是「每个场景取最新一张」（跨设备，老前端兼容）；
        # cardsBySerial 按串号分开，多机时前端要各显示各的实拍。
        info["cards"] = card_gallery.list_all()
        info["cardsBySerial"] = card_gallery.list_by_serial()
        if not devs:
            # 到这里说明没有一台设备处在任何状态（online / offline / unauthorized
            # 都没有）。再按「刚才还看得见吗」分两种：
            #   * 60 秒内见过 = USB 正在重新枚举 / adb transport 重注册（插第二台
            #     同型号机时最常见），几十秒内自己会好，别让用户以为要重插线；
            #   * 一直没见过 = 真没插线。这时才提示他检查连接。
            # 两种情况 connected 都是 false，只是文案与前端姿态不同。
            if time.time() - _last_devs_seen < 60:
                info["error"] = "设备连接中断，正在自动重连…（USB 重新枚举通常几秒内恢复）"
                info["transient"] = True
            else:
                info["error"] = ("未检测到设备。请确认 USB 已连接、已在开发者选项开启 USB 调试，"
                                 "并在手机弹窗点「允许」——正在自动重连。")
            return self._json(info)
        if not good:
            serial, st = devs[0]
            info["serial"] = serial
            info["error"] = (f"{_err_name(serial)} 状态异常（{st}）："
                             f"请在手机上点击「允许 USB 调试」后自动重连。")
            return self._json(info)

        # 先把每台设备的能力快照备齐。当前查看的那台同步算（首屏就要用），
        # 其余的交后台线程预热，避免设备一多状态接口就被 adb 拖慢。
        caps: dict[str, dict] = {}
        try:
            caps[cur] = _caps_for(cur, get_device(cur))
        except Exception:  # noqa: BLE001 —— 单台取不到就跳过，别拖垮整条状态
            pass
        for s in good:
            if s in caps:
                continue
            hit = _caps_cache.get(s)
            if hit and time.time() - hit[0] < _CAPS_TTL:
                caps[s] = hit[1]
        _warm_caps_async([s for s in good if s not in caps])
        info["caps"] = caps
        try:
            d = get_device(cur or None)
            T = _STATUS_PROBE_TIMEOUT
            w, h = d.screen_size(timeout=T)
            # model 用显示名（同型号两台也不会都叫 XYZ），label 是这一批里的唯一名
            _dl = next((x for x in info["devices"] if x["serial"] == d.serial), {})
            # 焦点与锁屏合并成一次 dumpsys；两者都是导航栏要用的状态。
            _focus, _kg = d.window_info(timeout=T)
            info.update(connected=True, serial=d.serial,
                        model=_dl.get("model") or d.model(timeout=T),
                        label=_dl.get("label") or "",
                        width=w, height=h, focus=_focus,
                        keyguard=_kg)
            # 电量与系统版本：读不到就给 -1 / 空串，前端据此隐藏对应显示。
            # 这两项各自一次 adb 往返，失败不影响其它字段。
            try:
                info["battery"] = d.battery_level(timeout=T)
                info["battery_status"] = d.battery_status(timeout=T)
            except Exception:
                info["battery"] = -1
                info["battery_status"] = ""
            try:
                info["android"] = d.android_version(timeout=T)
            except Exception:
                info["android"] = ""
            # 能力四项优先用刚算好的快照，省掉重复探测。
            cap = caps.get(d.serial) or {}
            # OOBE 国家：前端据此把「一键运行」置灰（节日卡片要求中国）
            info["country"] = cap.get("country") or _device_country(d)
            # root 检测：停电建议三张卡要求 root 版设备
            info["root"] = cap.get("root") or _device_root(d)
            # FANS 版检测：出行卡（接驳/检票口/航班）要求国内管线
            info["fans"] = cap.get("fans") or _device_fans(d)
            # 型号检测：NOTE 系列上纪念日策划案卡不出卡
            info["modelInfo"] = cap.get("modelInfo") or _device_model_info(d)
        except Exception as exc:
            info["error"] = str(exc)
        self._json(info)

    def _events_after(self, after: str, serial: str = ""):
        """返回 id > after 的事件（可只取某一台设备的）。

        事件 id 在进程内全局递增，每条都带 serial 字段：前端可以用一条游标
        同时跟所有设备，也可以按串号只看一台。

        注意：done 事件里带着完整 result，serialize 时必须排除，否则会把整个
        历史回放一遍、前端看到的永远是旧场景的 done。
        """
        try:
            after_id = int(after)
        except ValueError:
            after_id = 0
        want = str(serial or "").strip()
        if want:
            out = _session(want).events_after(after_id)
        else:
            out = []
            for sess in _all_sessions():
                out.extend(sess.events_after(after_id))
            out.sort(key=lambda e: e.get("id") or 0)
        # 只报「真的有内容或真在线」的会话：_session() 是懒建的，
        # 空串会话（没指定设备时 _resolve_serial 给的默认）不该出现在 runs 里，
        # 否则前端会拿一个 serial="" 的幽灵设备去渲染浮层。
        runs = {sess.serial: sess.snapshot() for sess in _all_sessions() if sess.serial}
        key = want or _selected or ""
        view = _peek_session(key)
        run = view.full_run() if view else Session("").full_run()
        # 只有没指定设备时才做「谁在跑就给谁」的兜底（老前端的单设备语义）；
        # 指定了设备就必须老老实实回那台的，否则前端会把别人的进度画到自己头上。
        if not want and not run["running"]:
            for sess in _all_sessions():
                if sess.run["running"]:
                    run = sess.full_run()
                    break
        # 回放历史事件时不带完整 result（可能很大且已经通过 done 事件给过）
        slim = []
        for e in out:
            if e.get("t") == "done" and isinstance(e.get("result"), dict):
                e = {k: v for k, v in e.items() if k != "result"}
            slim.append(e)
        self._json({"events": slim, "run": run, "runs": runs})

    def _screenshot(self, serial: str = ""):
        # 插拔/授权弹窗那一瞬 adb transport 会重新注册，这期间 device_list()
        # 短暂变空，get_device() 就抛「未检测到设备」。截图默认 5 秒轮一次、
        # 多机时几台一起轮，撞上这个窗口的概率不低，用户看到的就是一张红字报错。
        # 这里对失败分支重试一次（正常路径零额外延迟），抖动窗口通常几百毫秒就过去了。
        last: Exception | None = None
        for attempt in range(2):
            try:
                png = get_device(_resolve_serial(serial) or None).screenshot_png()
                return self._bytes(png, "image/png")
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt == 0:
                    time.sleep(0.4)
        return self._json({"error": str(last)}, 500)

    # ---------- POST ----------
    def do_POST(self):
        try:
            self._route_post()
        except Exception as exc:  # noqa: BLE001
            app_log.exception("POST " + self.path)
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _post_serial(self, body: dict) -> str:
        """POST 里的设备串号：body.serial 优先，其次 ?serial=，都没有交给兜底。"""
        raw = str(body.get("serial") or "").strip()
        if raw:
            return raw
        q = parse_qs(urlparse(self.path).query)
        return str((q.get("serial", [""])[0] or "")).strip()

    def _route_post(self):
        path = urlparse(self.path).path
        if path == "/api/run-history":
            try:
                rows = run_history.merge(self._body().get("records"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"records": rows})
        if path == "/api/scenario/pause":
            return self._ctrl_action("pause")
        if path == "/api/scenario/resume":
            return self._ctrl_action("resume")
        if path == "/api/scenario/stop":
            return self._ctrl_action("stop")
        if path == "/api/scenario/confirm":
            return self._confirm_answer()
        if path == "/api/scenario/ask":
            return self._ask_answer()
        if path.startswith("/api/scenario/"):
            return self._start(path[len("/api/scenario/"):])
        if path == "/api/scrcpy":
            return self._scrcpy()
        if path == "/api/device":
            return self._set_device()
        if path == "/api/device/restore-time":
            return self._restore_time()
        if path == "/api/device/restore-locale":
            return self._restore_locale()
        if path == "/api/update/apply":
            return self._download_update()
        if path == "/api/update/download":
            return self._download_update()
        if path == "/api/update/prepare":
            return self._prepare_update()
        if path == "/api/update/restart":
            return self._restart_update()
        self._json({"error": "not found"}, 404)

    def _ctrl_action(self, action: str):
        """运行中的场景控制：暂停 / 继续 / 结束（按设备）。"""
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        sess = _session(serial)
        with _lock:
            if not sess.run["running"]:
                return self._json({"error": "当前没有运行中的任务"}, 400)
            if action == "pause":
                sess.ctrl["paused"] = True
            elif action == "resume":
                sess.ctrl["paused"] = False
            elif action == "stop":
                sess.ctrl.update(stop=True, paused=False)
            paused = bool(sess.ctrl["paused"])
        # emit 内部还要拿 _lock，必须在锁外面发（_lock 不是可重入锁）
        sess.emit({"t": action, "no": 0})
        self._json({"ok": True, "paused": paused, "serial": serial})

    def _confirm_answer(self):
        """前端对「卡片是否已触发」的答复。ok: true=已触发 / false=未触发。"""
        body = self._body()
        if "ok" not in body:
            return self._json({"error": "缺少 ok 字段（true=已触发 / false=未触发）"}, 400)
        # 没带串号就找那台正在等答复的：两台同时跑到确认环节时不能答错设备
        serial = _resolve_serial(self._post_serial(body)
                                 or _serial_pending("confirm"))
        sess = _session(serial)
        with _lock:
            if not sess.confirm_state["pending"]:
                return self._json({"error": "当前没有等待中的卡片确认"}, 400)
            sess.confirm_state["ok"] = bool(body["ok"])
        sess.confirm_evt.set()
        self._json({"ok": True, "serial": serial})

    def _ask_answer(self):
        """前端对触发前询问（如 OOBE 国家是否为中国）的答复。ok: true=是 / false=否。"""
        body = self._body()
        if "ok" not in body:
            return self._json({"error": "缺少 ok 字段（true=是 / false=否）"}, 400)
        serial = _resolve_serial(self._post_serial(body) or _serial_pending("ask"))
        sess = _session(serial)
        with _lock:
            if not sess.ask_state["pending"]:
                return self._json({"error": "当前没有等待中的询问"}, 400)
            sess.ask_state["ok"] = bool(body["ok"])
        sess.ask_evt.set()
        self._json({"ok": True, "serial": serial})

    def _set_device(self):
        """多设备时指定「当前正在看」的设备串号。只接受当前在线（state=device）的串号。"""
        global _selected
        body = self._body()
        serial = str(body.get("serial") or "").strip()
        good = [s for s, st in _adb_devs() if st == "device"]
        if serial not in good:
            return self._json(
                {"error": f"{_err_name(serial)} 不在可用列表中"
                          f"（当前可用：{'、'.join(_err_name(s) for s in good) or '无'}）"}, 400)
        _selected = serial
        self._json({"selected": _selected, "devices": good})

    def _restore_time(self):
        """把设备「自动设置日期和时间」开关恢复成开（auto_time=1）。

        为什么需要这个端点
        ------------------
        后端所有走 `fast_clock.set_datetime` 的卡（重要日 8 卡、个人知识、
        频控顺延）都会先 `settings put global auto_time 0`，把设备时间跳到
        触发那一刻；出卡成功后收尾**故意不恢复**（见 _keep_time_after_run，
        一恢复联网就把时钟拉回真实时间，带存活期的卡当场过期）。于是这台
        设备的系统时间会一直停在触发时刻、而且自动校时是关的 —— 想回到真实
        时间只能点这里。

        以前这件事只能手工 `adb shell settings put global auto_time 1`，
        前端没有任何入口，等于后端有能力、界面调不出来。
        """
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        sess = _session(serial)
        if sess.run["running"]:
            # 跑场景时改系统开关会打架（场景可能正处在设时间的中途）
            return self._json({"error": "场景运行中，等它跑完再恢复设备时间"}, 409)
        try:
            dev = get_device(serial)
        except UiError as exc:
            return self._json({"error": str(exc)}, 400)
        try:
            out = fast_clock.restore_auto_time(dev)
        except Exception as exc:
            return self._json({"error": f"恢复失败：{type(exc).__name__}: {exc}"}, 500)
        self._json({"serial": serial, **out})

    def _restore_locale(self):
        """把设备语言恢复成中文（或请求里指定的 target）。

        为什么需要这个端点
        ------------------
        前端「触发语言」可以选英语 / 阿拉伯语，后端会真的调
        `cmd locale set-device-locale` 把整台手机的语言切过去，然后**不还原**。
        跑过一次阿语卡，桌面、系统弹窗、所有按中文认卡的场景（card_probe
        是纯子串匹配）就全跟着变 —— 而且界面上完全看不出是上一张卡留下的。

        **跑完不再自动还原**（2026-12-14 起按需求取消）：收尾 finally 只清掉
        locale_stash，手机会一直停在触发语言。所以这个端点现在是**唯一的还原入口**，
        和「恢复自动校时」同构：前端设备面板上的「恢复系统语言」按钮。
        """
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        target = str(body.get("target", "") or "").strip()
        sess = _session(serial)
        if sess.run["running"]:
            return self._json({"error": "场景运行中，等它跑完再恢复设备语言"}, 409)
        try:
            dev = get_device(serial)
        except UiError as exc:
            return self._json({"error": str(exc)}, 400)
        try:
            out = locale_switch.restore_locale(dev, target)
        except Exception as exc:
            return self._json(
                {"error": f"恢复失败：{type(exc).__name__}: {exc}"}, 500)
        # 手工点过之后快照就没意义了，清掉，免得下一轮 finally 又切一次
        sess.locale_stash = None
        self._json({"serial": serial, **out})

    def _apply_update(self):
        """开始更新：立刻返回，真正的下载/替换在后台线程里做。

        为什么不在请求里同步做完
        ------------------------
        更新要下载几 MB 再重启进程，同步做的话前端那条 fetch 会一直挂着，
        而且重启会把连接掐断、前端只看到网络错误、不知道到底成没成。所以
        这里立刻回 `{"started": true}`，进度由前端轮询 /api/update/status。

        有设备正在跑场景时拒绝更新：替换 exe/资源会打断正在跑的卡。
        """
        self._body()
        with _lock:
            if any(s.run["running"] for s in _all_sessions()):
                return self._json({"error": "有场景正在运行，等它跑完再更新"}, 409)
            rejection = github_update.reserve()
            if rejection:
                return self._json({"error": rejection}, 409)
        threading.Thread(target=github_update.apply, name="github-updater", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _download_update(self):
        source = str(self._body().get("source") or "github").strip()
        with _lock:
            rejection = github_update.reserve(source)
            if rejection:
                return self._json({"error": rejection}, 409)
        threading.Thread(target=github_update.download, args=(source,),
                         name="update-downloader", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _prepare_update(self):
        self._body()
        if updater.snapshot()["state"] != "downloaded":
            return self._json({"error": "请先下载更新"}, 409)
        updater._set(state="applying", detail="正在校验安装包…")
        threading.Thread(target=github_update.prepare_install, name="github-preparer", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _restart_update(self):
        self._body()
        with _lock:
            if any(s.run["running"] for s in _all_sessions()):
                return self._json({"error": "有场景正在运行，请结束后再重启"}, 409)
            rejection = github_update.restart()
            if rejection:
                return self._json({"error": rejection}, 409)
        self._json({"ok": True, "started": True})

    def _start(self, scenario_id: str):
        sce = SCENARIOS_BY_ID.get(scenario_id)
        if sce is None:
            return self._json({"error": f"未知场景 {scenario_id!r}"}, 404)
        body = self._body()
        want = str(body.pop("serial", "") or "").strip()
        serial = _resolve_serial(want)
        sess = _session(serial)
        with _lock:
            # 下载安装包只占用网络和磁盘，不触碰正在运行的场景；只有安装/重启才阻止运行。
            if updater.snapshot()["state"] in ("applying", "restarting"):
                return self._json({"error": "正在安装更新，请完成后再运行场景"}, 409)
            if sess.run["running"]:
                return self._json({"error": "已有任务在运行"}, 409)
            sess.ctrl.update(paused=False, stop=False)
            sess.run.update(running=True, result=None, error=None,
                            started_at=time.time(), finished_at=None)
        try:
            allowed = _allowed_params(sce, body)
            if (sce.get("module") is scenario_life_card
                    and allowed.get("card") in scenario_life_card.MUSIC_HEADSET_RULES
                    and allowed.get("headset") == "connected"):
                scenario_life_card.require_music_headset(get_device(serial or None))
        except UiError as exc:
            with _lock:
                sess.run.update(running=False, error=str(exc), finished_at=time.time())
            return self._json({"error": str(exc)}, 400)
        sess.thread = threading.Thread(target=_run_scenario,
                                       args=(serial, scenario_id, allowed),
                                       daemon=True)
        sess.thread.start()
        self._json({"started": True, "scenario": scenario_id,
                    "params": allowed, "serial": serial})

    def _scrcpy(self):
        exe = _find_scrcpy()
        if not exe:
            return self._json({
                "error": "未找到 scrcpy.exe。请到 GitHub 的 Genymobile/scrcpy releases "
                         "下载 Windows 版解压到 D:\\tools\\scrcpy\\，或用 --scrcpy 指定路径，"
                         "或设置环境变量 SCRCPY_PATH。"}, 404)
        try:
            body = self._body()
            d = get_device(_resolve_serial(self._post_serial(body)) or None)
            subprocess.Popen([exe, "-s", d.serial],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as exc:
            return self._json({"error": str(exc)}, 500)
        self._json({"launched": exe})


def _phone_remote_is_listening(host: str, port: int) -> bool:
    conn = HTTPConnection(host, port, timeout=0.5)
    try:
        conn.request("GET", "/api/version")
        response = conn.getresponse()
        if response.status != 200:
            return False
        info = json.loads(response.read(8192))
        return (
            isinstance(info, dict)
            and isinstance(info.get("version"), str)
            and info.get("runtime_version", info.get("version")) == _START_VERSION
            and info.get("frozen") is runtime_paths.is_frozen()
            and isinstance(info.get("install_root"), str)
            and Path(info["install_root"]) == updater.install_root()
        )
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        conn.close()


def _open_remote_browser(url: str) -> None:
    try:
        if webbrowser.open(url, new=2):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"未能自动打开浏览器，请在浏览器中访问 {url}", flush=True)


def _open_when_ready(host: str, port: int) -> None:
    url = f"http://{host}:{port}"
    for _ in range(25):
        if _phone_remote_is_listening(host, port):
            _open_remote_browser(url)
            return
        time.sleep(0.1)
    print(f"未能确认网页已就绪，请在浏览器中访问 {url}", flush=True)


def main():
    global _scrcpy
    ap = argparse.ArgumentParser(description="手机遥控台")
    ap.add_argument("--host", choices=(HOST,), default=HOST)
    ap.add_argument("--port", type=int, default=None,
                    help=f"指定端口（默认 {PORT}，不可用时尝试 {FALLBACK_PORT}）")
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--desktop-child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--scrcpy", default=None, help="手动指定 scrcpy.exe 路径")
    args = ap.parse_args()

    if args.scrcpy:
        if Path(args.scrcpy).is_file():
            _scrcpy = str(Path(args.scrcpy))
        else:
            print(f"警告：--scrcpy 指定的路径不存在，改为自动查找：{args.scrcpy}")

    if args.port is not None and not 0 <= args.port <= 65535:
        ap.error("--port 必须在 0 到 65535 之间")

    # 更新重启时旧进程还没完全退出，新进程抢端口会直接失败，而旧进程随后
    # 也退出了 —— 结果是「更新完程序就没了」。所以带 PHONE_REMOTE_RESTARTING
    # 启动时先等旧进程放手（最多 20 秒）；正常双击启动不等待。
    wait_s = 20.0 if os.environ.get("PHONE_REMOTE_RESTARTING") else 0.0
    deadline = time.monotonic() + wait_s
    port = PORT if args.port is None else args.port
    while True:
        try:
            srv = Server((args.host, port), Handler)
            break
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, errno.EACCES) and getattr(
                exc, "winerror", None
            ) not in (10013, 10048):
                raise
            if time.monotonic() < deadline:
                time.sleep(0.4)
                continue
            if port and _phone_remote_is_listening(args.host, port):
                url = f"http://{args.host}:{port}"
                print(f"手机遥控台已在运行: {url}")
                if args.desktop_child:
                    print(f"PHONE_REMOTE_REUSE {url}", flush=True)
                elif not args.no_open:
                    _open_remote_browser(url)
                return
            if args.port is None and port == PORT:
                port = FALLBACK_PORT
                # 更新前的实例也可能正在释放备用端口。
                deadline = time.monotonic() + wait_s
                continue
            if args.port is None and port == FALLBACK_PORT:
                port = 0
                continue
            raise OSError(f"无法绑定端口 {port}（{exc}），请用 --port 指定其他本地端口。") from exc

    url = f"http://{args.host}:{srv.server_port}"

    # 上一次更新可能留下 手机遥控台.exe.old-<pid> 之类的备份；现在新的已经
    # 跑起来了，把它们清掉（占用中的文件删不掉会静默跳过，不影响启动）。
    updater.cleanup_old()
    github_update.restore_result()
    github_update.restore_pending()

    app_log.install_thread_hook()
    app_log.startup(version=app_version.VERSION, url=url, pid=os.getpid(),
                    frozen=runtime_paths.is_frozen(),
                    state=str(runtime_paths.state_dir()),
                    log=str(app_log.dir()))

    print(f"手机遥控台 v{app_version.VERSION} 已启动: {url}", flush=True)
    print(f"scrcpy: {_find_scrcpy() or '未找到（网页上对应按钮会置灰）'}")
    print(f"adb: {_ADB or '未找到（请确认已安装 adb 并在 PATH 里）'}")
    print(f"状态目录: {runtime_paths.state_dir()}")
    print("只监听 127.0.0.1，局域网不可访问。Ctrl+C 退出。")

    if args.desktop_child:
        # 桌面宿主独占 stdin 写端。宿主退出时读到 EOF，后台不留孤儿进程。
        print(f"PHONE_REMOTE_READY {url}", flush=True)

        def stop_on_host_exit():
            sys.stdin.read()
            srv.shutdown()

        threading.Thread(target=stop_on_host_exit, name="desktop-lifetime", daemon=True).start()
    elif not args.no_open:
        threading.Thread(target=_open_when_ready, args=(args.host, srv.server_port),
                         name="open-browser", daemon=True).start()

    # 缩略图预热：场景中心首屏要几十张小图，冷启动时现缩大约 10ms/张。
    # 丢进后台线程慢慢烧，不挡启动、也不挡第一次请求（谁先到谁先算）。
    def _warm_thumbs():
        try:
            src_dir = WEB / "cards"
            files = sorted(src_dir.glob("*.png")) if src_dir.is_dir() else []
            card_thumbs.warm(files, widths=(96, 192))
        except Exception:  # noqa: BLE001 — 预热是纯优化，出错不该影响服务
            pass

    threading.Thread(target=_warm_thumbs, name="card-thumb-warm", daemon=True).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")
        app_log.shutdown("keyboard-interrupt")
    finally:
        srv.server_close()
        app_log.shutdown("serve_forever 返回")


if __name__ == "__main__":
    # --version / --check-update：给安装器和「命令行查更新」用，不起服务器
    if "--version" in sys.argv or "--check-update" in sys.argv:
        if "--check-update" in sys.argv:
            print(json.dumps(github_update.check(), ensure_ascii=False))
        else:
            print(app_version.VERSION)
        raise SystemExit(0)
    try:
        main()
    except Exception:
        # 打包成 exe 双击运行时没有父终端，异常一抛窗口就关掉了，
        # 用户只看到黑框一闪。停在这儿让报错留在屏幕上。
        app_log.exception("main 启动失败")
        traceback.print_exc()
        if runtime_paths.is_frozen():
            try:
                input("\n出错了，按回车关闭窗口…")
            except Exception:
                pass
        raise
