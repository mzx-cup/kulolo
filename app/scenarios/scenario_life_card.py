from __future__ import annotations

# 目标：导航卡（高德 / 腾讯 / 百度）/ 听歌卡 / 通用视频卡 / 通用音乐卡 /
#      喜马拉雅听书卡，7 个场景，中文卡片，真机出卡。
#
# 这七张卡走的是**同一条链路**：
#   发 AppSuggestEvent（app_list=[包名]）→ atomicbrain 的规则引擎把推荐列表
#   塞进 ExtraWrapper → 各 ability 依次判定 → 全过就 sendIntent 给桌面
#   → launcher3 的「智慧建议」小部件把卡渲染出来。
#
# 差异只在规则和前置条件上（都从 APK 里的 assets/rule/*.json 反编译读出来）：
#
#   card      rule  前置条件
#   navi      10057 高德已装 + 工作日 + 07-10 / 17-19 + 高德前台满 30 分钟
#   tencent_navi 10062 腾讯地图已装 + 工作日 + 07-10 / 17-19 + 前台满 30 分钟
#   baidu_navi   10059 百度地图已装 + 工作日 + 07-10 / 17-19 + 前台满 30 分钟
#   qqmusic   10023 QQ音乐已装 + 已连耳机 + 前台满 30 分钟 + 当前没在放歌
#   video     10102 白名单视频 App 之一 + 当天最多 2 次 + 当前没在放视频
#   music     10043 白名单音乐 App 之一 + 没插耳机 + 当前没在放音频
#   audiobook 10056 喜马拉雅已装 + 前台满 30 分钟
#
# 七张卡还都带 country=CN（ability 29 CountryArea）和 language=zh
# （ability 63 Language）。真机出厂 OOBE 国家是 NG，所以不带 mock 就跑不出来。
#
# 两个反复踩过的坑（改这个模块前务必先看）：
#   1) brain 的 AppUsageCollector **只在 App 失焦时结算会话**。保持前台不切走
#      时 usage 一直是上一次结算的值，跳系统时间也刷不出来（实测 usage 完全
#      不动）。所以 _accumulate() 结尾必须发一次 HOME。
#   2) 发事件必须用 subprocess 传列表参数。在 pwsh 里内联 JSON 一定被引号层
#      破坏，报 `createTestEvent failed: Unterminated string`。

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

import app.devices.apk_share as apk_share
import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
from app.devices.phone_ctl import ATOMIC_CORE_PKG, KEY_HOME, Device, UiError
from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)
from app.domain.trip_environment import cloud_environment_type

# ---------------------------------------------------------------- 卡片定义 --

# 共享盘（内网）路径：这几个 APK 都放在同一台文件服务器上，scenario_app_suggest
# 也用了同样的前缀。装不上时会被 _ensure_installed 报出来。
SHARE = r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk"

# 关键词都来自真机 dump 到的卡片文案（card_area_texts）。
# 注意：智能建议小部件的文案有**一轮延迟** —— 刚发完事件时读到的往往还是
# 上一张卡的文字。这里只用来「确认这张卡在」，找到即可，不做时序推断。
NAVI_KEYWORDS = ("查路线", "查地点", "附近充电桩", "去公司", "回家",
                 "高德地图", "Amap", "Navigate",
                 "الاتجاهات", "موقع", "محطات الشحن", "الذهاب إلى العمل", "المنزل")
# 腾讯地图通勤卡文案：与高德同构（同一张 map_widget 模板换包名），真机出卡后
# 以 card_area_texts 校准。这里先按高德那套通用文案 + 腾讯品牌词覆盖。
TENCENT_KEYWORDS = ("查路线", "查地点", "附近充电桩", "去公司", "回家",
                    "腾讯地图", "Tencent Maps", "Tencent Map", "Navigate",
                    "الاتجاهات", "موقع", "محطات الشحن", "الذهاب إلى العمل", "المنزل")
# 百度地图通勤卡文案：同高德/腾讯（同一张 map_widget 模板换包名），真机出卡后
# 以 card_area_texts 校准。先按高德那套通用文案 + 百度品牌词覆盖。
BAIDU_KEYWORDS = ("查路线", "查地点", "附近充电桩", "去公司", "回家",
                  "百度地图", "Baidu Maps", "Baidu Map", "Navigate",
                  "الاتجاهات", "موقع", "محطات الشحن", "الذهاب إلى العمل", "المنزل")
QQMUSIC_KEYWORDS = ("已播歌曲", "最近播放", "我喜欢", "喜欢",
                    "Played songs", "Recently played", "I like",
                    "الأغاني المُشغَّلة", "تشغيل حديث", "المفضلة")
# 英文视频卡的标题实测是「Videos for / You」（dump 里 &#10; 折行，
# match_any 折叠空白后是「Videos for You」）。原来的 Watch videos /
# Recommended videos 是设计稿上的写法，真机根本没出现过 —— 缺这一条就
# 会把已经出来的视频卡误判成「槽位被别的卡占着」。
VIDEO_KEYWORDS = ("精彩视频", "为你推荐视频", "Videos for you", "Videos for",
                  "Watch videos", "Recommended videos",
                  "مقاطع فيديو", "فيديوهات موصى بها")
VIDEO_INTENT = "transsion.intent.aitips.AITIPS_video_Recent"
VIDEO_TPK_SERVICE = "84845"
COMMUTE_INTENTS = {
    "navi": "transsion.intent.aitips.AITIPS_Commute_Widget_Amap",
    "tencent_navi": "transsion.intent.aitips.AITIPS_Commute_Widget_Tencent",
    "baidu_navi": "transsion.intent.aitips.AITIPS_Commute_Widget_Baidu",
}
MUSIC_KEYWORDS = ("专属音乐", "为你推荐音乐", "Music for you", "Recommended music",
                  "موسيقى مخصصة", "موسيقى موصى بها")
AUDIOBOOK_KEYWORDS = ("最近订阅", "暂无已订阅的专辑", "发现专辑",
                      # 登录态会把空状态替换成订阅/续播内容，标题不一定带
                      # “最近订阅”；这些词来自 X6765 上喜马拉雅“我的”页和
                      # 登录态卡片的可见文案。
                      "我的订阅", "订阅内容", "订阅专辑", "继续收听",
                      "Recently subscribed", "Recent subscriptions", "My subscriptions",
                      "Subscribed albums", "No album subscriptions", "No subscriptions yet",
                      "You haven't subscribed to any albums", "Discover albums",
                      "Explore albums", "Find albums", "Continue listening",
                      "Resume listening", "Ximalaya Audiobook", "Himalaya Audiobook",
                      "Subscriptions",
                      "الاشتراكات الأخيرة", "اكتشف الألبومات")

# 卡片 key → 定义。main.py 的 hidden={"card": key} 就是从这里取。
CARDS: dict[str, dict] = {
    "navi": {
        "app": "com.autonavi.minimap",
        "label": "导航卡片（高德通勤）",
        "rule_id": "10057",
        # 最近 7 天前台时长门槛（分钟）。规则里 ability 26 是
        # extra={"day_limit":7,"time_limit":30}，判定用 usage > 30*60000。
        "need_usage_min": 30,
        "need_headset": False,
        # (start_h, start_m, end_h, end_m) * n：规则 10057 的 ability 2 是
        # RANGE ["07_00_00","10_00_00","17_00_00","19_00_00"]，两段窗口。
        "window": ((7, 0), (10, 0), (17, 0), (19, 0)),
        "weekday_only": True,
        "apk": None,
        # 必须是空。10057 的 ability 9 白名单里**只有** com.autonavi.minimap
        # （extra.app_rank=10），百度/腾讯各有自己的规则（10059 / 10062）。
        # 用 com.baidu.BaiduMap 发 AppSuggestEvent 过不了 10057 的 ability 9 ——
        # 既装错包，又必然不出卡，等于白等一次下载安装。
        # 高德没装时由 _ensure_installed 按包名去盘上装高德（本文件 789 起）。
        "alt_apps": (),
    },
    "qqmusic": {
        "app": "com.tencent.qqmusic",
        "label": "听歌卡片（QQ 音乐）",
        # 默认按未接耳机的使用习惯触发。
        "rule_id": "10044",
        "need_usage_min": 30,
        # 10044 的 ability 18 是 CONTAIN ["0"]，也就是**不插耳机**的那支。
        "need_headset": False,
        "trigger": "app",
        "window": None,
        "weekday_only": False,
        # 官方下载站的两个包（20.9.9.8 / APKPure 20.6.0.8）lib 全是 armeabi-v7a，
        # 64 位机器直接 INSTALL_FAILED_NO_MATCHING_ABIS。这个 arm64 包是从测试机上
        # `pm path com.tencent.qqmusic` 的 base.apk 原样 pull 出来的（161 个 .so
        # 全 arm64-v8a），包名与 versionCode 都没动，能装回去。
        "apk": f"{SHARE}\\QQMusic_20.9.5.8_arm64.apk",
        "alt_apps": (),
    },
    "video": {
        "app": "com.google.android.youtube",
        "label": "通用视频卡片",
        "rule_id": "10102",
        "need_usage_min": 0,
        "need_headset": False,
        "window": ((10, 0), (22, 0)),
        "weekday_only": False,
        "apk": None,
        # 规则里 ability 9 的白名单（app_rank=2，只看推荐列表前 2 个）。
        "alt_apps": ("com.google.android.videos", "com.instagram.android",
                     "com.ss.android.ugc.aweme", "tv.danmaku.bili"),
        # 只在「用户没指定包名」时生效：按这个顺序挑第一个已装的。
        # 和音乐卡同一个事故（写死 youtube 且已装就直接用，国内机器上永远
        # 选不到用户真在用的 App），所以同样让国内视频 App 排前面，
        # YouTube 只做兜底。下面每个包都逐条核对过在 10102 的白名单里。
        "prefer": ("com.ss.android.ugc.aweme", "tv.danmaku.bili",
                   "com.smile.gifmaker", "com.tencent.qqlive",
                   "com.qiyi.video", "com.youku.phone"),
    },
    "music": {
        "app": "com.google.android.apps.youtube.music",
        "label": "通用音乐卡片",
        "rule_id": "10043",
        "need_usage_min": 0,
        "need_headset": False,
        "window": ((10, 0), (22, 0)),
        "weekday_only": False,
        # apk 留空：这张卡不再写死某个安装包路径，用户选了谁就按包名去
        # 共享盘找（apk_share.find），见 _ensure_installed。
        "apk": None,
        # 只在「用户没指定包名」时生效：按这个顺序挑第一个已装的，
        # 一个都没装就按同样顺序去盘上找包安装。
        # 中文用户手机上装的是网易云/酷狗/酷我，YouTube Music 只是兜底 ——
        # 以前写死 youtube 优先，结果国内机器上永远用它，白名单里那些
        # 真正会用的 App 一次都没被选过。
        "prefer": ("com.netease.cloudmusic", "com.kugou.android"),
        "alt_apps": ("com.netease.cloudmusic", "com.kugou.android"),
    },
    "audiobook": {
        "app": "com.ximalaya.ting.android",
        "label": "听书卡片（喜马拉雅）",
        "rule_id": "10056",
        "need_usage_min": 30,
        "need_headset": False,
        "window": None,
        "weekday_only": False,
        "apk": f"{SHARE}\\Ximalaya_android.apk",
        "alt_apps": (),
    },
    "tencent_navi": {
        "app": "com.tencent.map",
        "label": "导航卡片（腾讯通勤）",
        "rule_id": "10062",
        "need_usage_min": 30,
        "need_headset": False,
        "window": ((7, 0), (10, 0), (17, 0), (19, 0)),
        "weekday_only": True,
        # 腾讯地图 arm64 包已下到共享盘；显式给出路径，装不上时报得更清楚。
        "apk": f"{SHARE}\\TencentMap_11.8.1.6031_arm64.apk",
        "alt_apps": (),
    },
    "baidu_navi": {
        "app": "com.baidu.BaiduMap",
        "label": "导航卡片（百度通勤）",
        "rule_id": "10059",
        "need_usage_min": 30,
        "need_headset": False,
        "window": ((7, 0), (10, 0), (17, 0), (19, 0)),
        "weekday_only": True,
        # 百度地图 arm64 包已下到共享盘（官网直链，包名已核实 com.baidu.BaiduMap）。
        "apk": f"{SHARE}\\BaiduMap_22.2.20.1_arm64.apk",
        "alt_apps": (),
    },
}

COMMUTE_CARDS = frozenset(("navi", "tencent_navi", "baidu_navi"))
PROD_CLOUD_CARDS = COMMUTE_CARDS | {"audiobook", "qqmusic"}
MEDIA_CARDS = frozenset(("qqmusic", "music", "video"))
RULE_CONTROLLED_CARDS = COMMUTE_CARDS | MEDIA_CARDS | {"audiobook"}
MUSIC_HEADSET_RULES = {"qqmusic": "10023", "music": "10042"}


def require_music_headset(dev: Device) -> int:
    audio = dev.shell_timeout("dumpsys media.audio_policy", timeout=5) or ""
    outputs = re.search(r"Available output devices\s*\(\d+\):([\s\S]*?)"
                        r"(?=\n\s*Available input devices|\Z)", audio, re.IGNORECASE)
    if not outputs:
        raise UiError("无法读取手机的音频设备，请确认手机在线后重试。")
    devices = set(re.findall(r"\{AUDIO_DEVICE_OUT_([A-Z_0-9]+)", outputs[1]))
    # 原子感知的 HeadsetPlugDataProvider：有线 state/type=1，蓝牙 state/type=2。
    if devices.intersection({"WIRED_HEADSET", "WIRED_HEADPHONE", "USB_HEADSET"}):
        return 1
    if any(device.startswith(("BLUETOOTH_A2DP", "BLUETOOTH_SCO", "BLE_HEADSET"))
           or device == "HEARING_AID" for device in devices):
        return 2
    raise UiError("未检测到已连接的耳机。请连接蓝牙或有线耳机后重试，或选择「不带耳机」。")


def next_available_time(info, target):
    """规则窗口内最早的未来时刻；不回拨，不修改展示记录。"""
    import datetime as dt
    if info.get("weekday_only"):
        return next_commute_time(target)
    window = info.get("window")
    if not window:
        return target
    for _ in range(2):
        for i in range(0, len(window), 2):
            left = target.replace(hour=window[i][0], minute=window[i][1], second=0, microsecond=0)
            right = target.replace(hour=window[i+1][0], minute=window[i+1][1], second=0, microsecond=0)
            if target < left:
                return left
            if target < right:
                return target
        target = (target + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    raise UiError("未找到下一个可触发时段")


def ensure_rule_window(dev, info):
    import datetime as dt
    now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
    target = next_available_time(info, now)
    if target != now:
        dev.log(f"进入规则有效时段：{now} → {target}")
        if not fast_clock.set_datetime(dev, target.date(), target.hour, target.minute, log=dev.log):
            raise UiError("无法切换到有效时段，停止投递事件")
        actual = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        if actual < target or next_available_time(info, actual) != actual:
            raise UiError("设备尚未进入有效时段，停止投递事件")
    return target


def next_commute_time(target):
    """PD 通勤窗口：只向前查找周一至周五 [07,10)、[17,19)。"""
    import datetime as dt
    for _ in range(8):
        if target.weekday() < 5:
            for start, end in ((7, 10), (17, 19)):
                left = target.replace(hour=start, minute=0, second=0, microsecond=0)
                right = target.replace(hour=end, minute=0, second=0, microsecond=0)
                if target < left:
                    return left
                if target < right:
                    return target
        target = (target + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    raise UiError("未找到下一个工作日通勤时段")


def ensure_commute_window(dev, info):
    """每次通勤事件前复核真实设备时间，覆盖攒时长或跳时后跨窗。"""
    import datetime as dt
    now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
    target = next_commute_time(now)
    if target != now:
        dev.log(f"按 PD 跳过非工作日/非通勤时段：{now} → {target}")
        if not fast_clock.set_datetime(dev, target.date(), target.hour, target.minute, log=dev.log):
            raise UiError("无法进入工作日通勤窗口，停止投递地图事件")
        actual = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        if next_commute_time(actual) != actual or actual < target:
            raise UiError("设备时间未进入目标通勤窗口，停止投递地图事件")
    return target

CARD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "navi": NAVI_KEYWORDS,
    "qqmusic": QQMUSIC_KEYWORDS,
    "video": VIDEO_KEYWORDS,
    "music": MUSIC_KEYWORDS,
    "audiobook": AUDIOBOOK_KEYWORDS,
    "tencent_navi": TENCENT_KEYWORDS,
    "baidu_navi": BAIDU_KEYWORDS,
}

# 规则里两个通用前提。
CLOUD_PKG = card_inject.DEMO_HOST_PKG
CLOUD_ACTIVITY = card_inject.DEMO_HOST_ACTIVITY
BRAIN_PKG = "com.transsion.atomicbrain"
# 直投通道（组件 + action）不在这里写死：新固件的 atomicbrain 裁掉了
# .debug.DebugService，实际入口可能是 DemoHost 的 .RuleMockService，
# 由 card_inject.resolve_channel 运行时挑，缺 DemoHost 会自动装。

# 出卡后盯小部件的时长。卡片不是同步出来的，实测 5~20 秒都有可能。
CHECK_WINDOW_SEC = 20
# 发完事件到读日志之间的等待：规则判定在 TranThreadPool 里异步跑，日志会晚几秒。
LOG_SETTLE_SEC = 4.5

# 规则是靠 active_abilities 里那个能力的事件驱动的，发错事件等于没发。
_TRIGGER_LABEL = {
    "app": "AppSuggestEvent",
    "headset": "HEADSET_PLUG（插入耳机）",
}

# 兜底的 adb 路径。PATH 里没有 adb 是这台机器的常态，不能只依赖 "adb"。
ADB_CANDIDATES = (r"C:\Program Files\ADB\adb.exe", r"C:\adb\adb.exe")

_RE_USAGE = re.compile(r"AppUsageTimeAbility: isAbilityMatch:usage=(\d+)")
_RE_USAGE_PERIOD_APP = re.compile(r"AppUsagePeriodAbility: isAbilityMatch:value=([\w.]+) matched")
_RE_NOT = re.compile(r"not match:sb=([\d,]*)\s+ruleId=(\d+)")
_RE_SEND = re.compile(r"sendIntent ruleId=(\d+)")
# 注意：**match 那一行不带 ruleId**，not match 才带。真机实测：
#   isRuleMatch AND match:sb=9,18,2,21,22,57,
#   isRuleMatch AND not match:sb=9, ruleId=10102
# 所以 ruleId 这里必须可选，归属靠 _segments_for_rule 切出来的段来判定；
# 写成必选会让「规则明明整条通过」被判成没通过（踩过）。
_RE_MATCH = re.compile(r"isRuleMatch AND match:sb=([\d,]*)\s*(?:ruleId=(\d+))?")
_RE_COUNTRY = re.compile(r"getCountry (?:mockCountry|oobeCountry)=(\w+)")
# 每条规则评估前会打一条它自己的开关行，是「这条规则的能力日志从这里开始」的界桩：
#   TAB.RuleSetting: isRuleSkip:ruleId=10102 key=atomic_switch_item_... value=1
_RE_RULESET = re.compile(r"isRuleSkip:ruleId=(\d+)")
# 能力 21（MinTimeIntervalAbility）判定时会打出它自己记的「上次出卡时刻」
# 和间隔值，形如：
#   MinTimeIntervalAbility: isAbilityMatch:formatStr=2026-11-26 16_05_00
#   MinTimeIntervalAbility: isAbilityMatch:value=2 type=HOUR
# 这两条是推算「还要等多久」的唯一依据 —— brain 把时刻存在自己的库里，
# 系统时钟回拨不会把它变小（踩过：时钟被拨回真实日期后永远卡在能力 21）。
_RE_MIN_INTERVAL = re.compile(
    r"MinTimeIntervalAbility: isAbilityMatch:formatStr="
    r"(\d{4})-(\d{2})-(\d{2}) (\d{2})_(\d{2})_(\d{2})")
_RE_MIN_INTERVAL_NEED = re.compile(
    r"MinTimeIntervalAbility: isAbilityMatch:value=(\d+) type=(\w+)")


# ------------------------------------------------------------------ 底层 --

def _adb_bin() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for cand in ADB_CANDIDATES:
        if Path(cand).is_file():
            return cand
    return "adb"


def _adb(dev: Device, *args: str) -> tuple[int, str]:
    """直接调 adb（装包 / 临时命令用），返回 (rc, 合并输出)。"""
    try:
        p = subprocess.run(
            [_adb_bin(), "-s", dev.serial, *args],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=900,
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:  # noqa: BLE001 - 装包失败要把原因报给用户
        return 1, f"{type(exc).__name__}: {exc}"


def _pkg_installed(dev: Device, package: str) -> bool:
    if "package:" not in dev.shell(f"pm path {package}"):
        return False
    if package == "com.instagram.android":
        version = dev.shell("dumpsys package com.instagram.android | grep versionName")
        current_version = re.search(r"versionName=([^\r\n]+)", version)
        if current_version and "stub" in current_version[1].lower():
            dev.log("Instagram 当前为预装占位包，需要安装完整客户端")
            return False
    return True


# 数 APK 里 lib/<abi>/ 下有几条 .so、读设备 abilist —— 用来在装之前判断
# ABI 对不上。实现在 apk_share 里（那边要按包名扫盘，ABI 预检是同一份逻辑），
# 这里只保留同名包装，免得两处各写一遍 zipfile 扫描。
_abi_of = apk_share.abi_of
_device_abis = apk_share.device_abis


def _service_component(dev: Device) -> str | None:
    """找接收 DISPATCH_EVENT 的服务组件（隐式启动会 Not found，必须带 -n）。

    实现在 card_inject 里（那条路径会先查 brain 通道再查 core 通道，且带
    fallback 正则），这里只保留同名包装，免得两个模块各自解析 query-services
    的输出 —— XOS 17 是分块格式，正则写岔了就会把所有卡都判成「没装测试包」。
    """
    return card_inject._query_component(dev, card_inject.CORE_DISPATCH_ACTION)


def _dispatch_ok(out: str) -> bool:
    """这条 mock 投递有没有真的送达（判定统一交给 card_inject）。"""
    return card_inject.dispatch_ok(out)


def _dispatch(dev: Device, data_type: str, payload: dict | None,
              *, foreground_demo_host: bool = False) -> str:
    """投递一条 mock 事件。

    组件和 action 由 ``card_inject.resolve_channel`` 挑（老固件是 brain 的
    DebugService，17.00.00.119 起是 DemoHost 的 RuleMockService），**只用
    am start-service** —— DebugService 不调 startForeground，用
    start-foreground-service 会 5 秒后抛
    ForegroundServiceDidNotStartInTimeException 并弹框抢焦点。
    """
    data = json.dumps(payload or {}, separators=(",", ":"))
    def send(component: str, action: str, *, foreground: bool = False) -> str:
        if data_type == "AppSuggestEvent":
            for key in COMMUTE_CARDS:
                if CARDS[key]["app"] in (payload or {}).get("app_list", []):
                    ensure_commute_window(dev, CARDS[key])
            for key in ("music", "video"):
                info = CARDS[key]
                supported = set(info.get("prefer", ())) | set(info.get("alt_apps", ())) | {info["app"]}
                if key == "music":
                    supported.add("cn.kuwo.player")
                if supported.intersection((payload or {}).get("app_list", [])):
                    ensure_rule_window(dev, info)
        cmd = (
            f'am start-service --user 0 -n {component} '
            f'-a "{action}" '
            f'--es "data_type" "{data_type}" '
            f'--es "action_type" "listener" '
            f"--es \"json_data\" '{data}'"
        )
        if not foreground:
            return dev.shell(cmd)

        # am can report success before RuleMockService.onCreate fails under XOS's
        # foreground-service restriction. Keep its activity visible through startup.
        dev.log("把原子化模拟器切到前台，确保系统允许推荐事件服务启动")
        try:
            dev.shell(f"am start -W -n {card_inject.DEMO_HOST_MAIN}")
            dev.wait_focus(card_inject.DEMO_HOST_PKG + "/", timeout=8)
            out = dev.shell(cmd)
            time.sleep(1)
            return out
        finally:
            dev.key(KEY_HOME)

    component, action = card_inject.resolve_channel(dev)
    if foreground_demo_host and component == card_inject.DEMO_HOST_SERVICE:
        return send(component, action, foreground=True)
    out = send(component, action)
    if _dispatch_ok(out):
        return out

    # Android 14+ 会在 DemoHost 进程退到后台后拒绝 start-service。这个状态
    # 很容易发生在上一轮卡片检查、回桌面或切换日期之后；服务本身仍然存在，
    # 不能把它误报成“RuleMockService 没起来”。强制预热一次后只重投这一条。
    host = component.split('/', 1)[0]
    if host == card_inject.DEMO_HOST_PKG:
        card_inject.warm_demo_host(dev, force=True)
        component, action = card_inject.resolve_channel(dev)
        retry = send(component, action)
        if _dispatch_ok(retry):
            return retry
        return f"{out}\n重试后：{retry}"
    return out


def _read_rule_logs(dev: Device) -> str:
    """读取这一轮的规则日志。

    尾巴必须留得够长。260 行时踩过：改系统时间会让 brain 重启
    （TAB.FlightService: system time changed），重启后**所有**规则一起重评，
    日志量暴涨，本规则这一轮开头那条 parseRuleEntity:sendIntent ruleId=...
    直接被挤出窗口 —— 于是 _fire_probe 认不到「规则其实通过了」，转头去读别的
    规则的能力日志，报出一个完全无关的失败能力（真机上是 10102 已经出卡却报卡在 9）。

    清日志是每次 _fire_probe 自己做的（logcat -c），窗口里只有本轮，
    放宽到 1200 行不会串到上一轮。
    """
    # Athena 那些行是埋点噪声，会把真正有用的规则日志挤掉。
    return dev.shell("logcat -d | grep 'TAB\\.' | grep -v Athena | tail -1200")


def _segments_for_rule(logs: str, rule_id: str) -> list:
    """按 isRuleSkip 界桩把日志切开，只交出属于本规则的那些段（按时间顺序）。

    为什么必须切：清完日志发一个事件，正常情况只有本规则会打能力日志；但
    **改系统时间会让 brain 重启**（TAB.FlightService: system time changed），
    重启后所有规则一起重评，几十条规则的能力日志挤在同一个窗口里。不切段就会
    串味 —— 真机上 10102 明明过了，能力 21 的取证却读到别条规则的行，算出
    14400（4 小时）这种根本不属于这条规则的间隔。

    界桩是每条规则评估前打的那行开关日志（_RE_RULESET）。一条界桩都没有时
    返回空列表，调用方退回「整窗口 + 按 rule_id 过滤」的老路。
    """
    starts = [(m.start(), m.group(1)) for m in _RE_RULESET.finditer(logs)]
    if not starts:
        return []
    out = []
    for i, (pos, rid) in enumerate(starts):
        if rid != rule_id:
            continue
        # 这一段到下一行界桩为止 —— 同一条规则连评两轮也会被切成两段，正是想要的。
        nxt = starts[i + 1][0] if i + 1 < len(starts) else len(logs)
        out.append(logs[pos:nxt])
    return out


def _segment_for_rule(logs: str, rule_id: str) -> str:
    """本规则最后一段；没有界桩时退回「只留含 rule_id 的行」。"""
    segs = _segments_for_rule(logs, rule_id)
    if segs:
        return segs[-1]
    return "\n".join(ln for ln in logs.splitlines() if rule_id in ln)


# ------------------------------------------------------- 能力 21（最小间隔）--
#
# MinTimeIntervalAbility 记的是「这条规则上次成功出卡的时刻」，存在 brain 自己的
# 库里（不是系统时钟）。判定条件是 now - 上次出卡 >= extra 给的间隔。
#
# 这个记录**不会跟着系统时钟回拨变小**。踩过的坑：跑测把设备时间推到未来并出了
# 卡，之后再"把时间调回真实日期"，能力 21 就永远过不去 —— 只能让时钟越过
# 「上次出卡 + 间隔」，否则等多久都没用。所以这里不去改记录（无 root 清不掉
# brain 的库），而是反过来把时钟往前推到刚过线的那一刻。

def _interval_seconds(value: int, unit: str) -> int:
    """把 extra 里的 (2, HOUR) 换算成秒。"""
    if not value:
        return 0
    u = (unit or "").upper()
    if u.startswith("SECOND"):
        return value
    if u.startswith("MINUTE"):
        return value * 60
    if u.startswith("HOUR"):
        return value * 3600
    if u.startswith("DAY"):
        return value * 86400
    if u.startswith("WEEK"):
        return value * 86400 * 7
    if u.startswith("MONTH"):
        return value * 86400 * 30
    return value * 3600


def _parse_shown(text: str | None):
    """把 '2026-11-26 16_05_00' 解析成 datetime；解析不了返回 None。"""
    if not text:
        return None
    import datetime as dt

    try:
        return dt.datetime.strptime(text.strip(), "%Y-%m-%d %H_%M_%S")
    except ValueError:
        return None


def _bump_clock_for_interval(dev: Device, r: Runner, info: dict, probe: dict):
    """把系统时钟推到「上次出卡 + 间隔」之后一点点，返回新的 day。

    找不到可用证据时返回 None，交给调用方放弃。
    """
    import datetime as dt

    shown = _parse_shown(probe.get("min_interval"))
    need = probe.get("min_interval_need")
    if shown is None or not need:
        return None
    # brain 重启后计数会归零成 1970-01-01，那种情况能力 21 本来就是放行的。
    if shown.year < 2000:
        return None

    clock = fast_clock.read_clock_text(dev)
    try:
        now = dt.datetime.strptime(clock.strip(), "%Y-%m-%d %H:%M:%S")
    except (ValueError, AttributeError):
        return None

    ready = shown + dt.timedelta(seconds=need)
    if now >= ready:
        return None  # 已经过了还要再拦，就不是 21 的问题了

    target = ready + dt.timedelta(minutes=2)  # 留 2 分钟余量，别卡在边界
    if info.get("window"):
        target = next_available_time(info, target)
    r.step(f"能力 21：上次出卡是 {shown:%Y-%m-%d %H:%M:%S}，要隔 "
           f"{need // 60} 分钟才算达标 —— 把时钟推到 {target:%Y-%m-%d %H:%M}")
    r.log(f"注意：这是 brain 记下的未来时刻，只能靠往前拨时钟越过它，"
          f"等待或调回真实日期都不会放行。")

    new_day = target.date()
    set_system_datetime(dev, r, new_day, target.hour, target.minute)
    return new_day


def _fire_probe(dev: Device, app: str, rule_id: str,
                settle: float = LOG_SETTLE_SEC, trigger: str = "app") -> dict:
    """清日志 → 发驱动事件 → 读日志，返回这一轮的判定结果。

    trigger 决定发哪个事件来驱动规则评估 —— 规则里的 active_abilities 写的是
    哪个能力，就必须发对应的那个事件，否则 RuleManager 压根不会评估这条规则：
      app      AppSuggestEvent（ability 9，导航/视频/音乐/听书都靠它）
      headset  HEADSET_PLUG（ability 18，QQ 音乐 10023 只认这个）

    返回 {matched, usage, blocked, country, dispatch_ok, logs}：
      matched  规则整条通过（有 sendIntent/login conflictGroup 那条）
      usage    brain 自己统计的前台时长（毫秒），没有就 None
      blocked  没通过时 sb= 列表里最后一个能力编号（就是失败的那个）
      logs     只含本规则那几段日志（别人的规则行已剔除，看日志不会串味）
    """
    commute = next((CARDS[k] for k in COMMUTE_CARDS if CARDS[k]["rule_id"] == rule_id), None)
    if commute:
        ensure_commute_window(dev, commute)
    media = next((CARDS[k] for k in ("music", "video")
                  if rule_id in (CARDS[k]["rule_id"], MUSIC_HEADSET_RULES.get(k))), None)
    if media:
        ensure_rule_window(dev, media)
    dev.shell("logcat -c")
    if trigger == "headset":
        headset = require_music_headset(dev)
        if rule_id == MUSIC_HEADSET_RULES["music"]:
            # 能力 19 也读取 AppSuggest 保存的排名，先准备推荐列表，再由耳机事件评估。
            seed = _dispatch(dev, "AppSuggestEvent", {"app_list": [app]}, foreground_demo_host=True)
            if not _dispatch_ok(seed):
                raise UiError(f"通用音乐的 AppSuggestEvent 投递失败：{seed[:240]}")
            headset = require_music_headset(dev)
        out = _dispatch(dev, "HEADSET_PLUG", {"state": headset, "type": headset},
                        foreground_demo_host=True)
    else:
        out = _dispatch(dev, "AppSuggestEvent", {"app_list": [app]},
                        foreground_demo_host=rule_id == CARDS["video"]["rule_id"])
    time.sleep(settle)
    logs = _read_rule_logs(dev)
    # 只认本规则自己的那几段：brain 重启会把几十条规则一起重评，同窗口里
    # 别人的能力日志会串进来（matched/blocked 本身按 rule_id 过滤过，
    # 但能力 21 的时刻行里不带 rule_id，只能靠分段）。
    segments = _segments_for_rule(logs, rule_id)
    scope = segments or ["\n".join(ln for ln in logs.splitlines() if rule_id in ln)]

    usage = None
    for m in _RE_USAGE.finditer("\n".join(scope)):
        val = int(m.group(1))
        usage = val if usage is None else max(usage, val)
    usage_app = None
    for m in _RE_USAGE_PERIOD_APP.finditer("\n".join(scope)):
        usage_app = m.group(1)

    # sb= 里最后一个编号才是判定失败的那个，前面都是已经通过的。
    # 但同一条规则在一段日志里可能出现多条 not match 行（成功后的二轮评估只打
    # sb=9 这种很短的列表），只取「最后一条」会被短列表覆盖掉真正的失败能力。
    # 取「元素最多」的那条：通过的能力越多说明评估越完整，末尾才是真失败项。
    blocked = None
    blocked_all = []
    best_len = -1
    for m in _RE_NOT.finditer("\n".join(scope)):
        if m.group(2) != rule_id:
            continue
        ids = [x for x in m.group(1).split(",") if x]
        blocked_all.append(",".join(ids))
        if len(ids) >= best_len and ids:
            best_len = len(ids)
            blocked = ids[-1]

    # match 那一行不带 ruleId（见 _RE_MATCH 上面的注释），归属只能靠段：
    # 段是「这条规则的 isRuleSkip 界桩」到「下一条界桩」，段里出现的 match 就是它的。
    matched = False
    for piece in scope:
        for m in _RE_MATCH.finditer(piece):
            rid = m.group(2)
            if rid is None or rid == rule_id:
                matched = True
    for m in _RE_MATCH.finditer(logs):
        if m.group(2) == rule_id:
            matched = True
    if not matched and re.search(rf"sendIntent ruleId={rule_id}\b", logs):
        matched = True

    country = None
    for m in _RE_COUNTRY.finditer(logs):
        country = country or m.group(1)

    # 能力 21 的取证：只在「本规则自己的那几段」里找。
    # 一是别的规则也打一模一样的 MinTimeIntervalAbility 行（同窗口里几十条），
    #    取最后一条会拿到别人的间隔；
    # 二是段内还要截到本规则的判定行之前 —— brain 总是「能力日志先打完，再打
    #    isRuleMatch」，算了判定行之后的行会偏。
    last_shown = None
    need_sec = None
    for piece in scope:
        cut = len(piece)
        for rx in (_RE_NOT, _RE_MATCH):
            for m in rx.finditer(piece):
                # match 行没有 ruleId（group(2) 是 None），段内的就是本规则的。
                rid = m.group(2)
                if (rid is None or rid == rule_id) and m.start() < cut:
                    cut = m.start()
        head = piece[:cut]

        shown = None
        for m in _RE_MIN_INTERVAL.finditer(head):
            shown = m.group(0).split("formatStr=", 1)[1]
        need = None
        for m in _RE_MIN_INTERVAL_NEED.finditer(head):
            need = _interval_seconds(int(m.group(1)), m.group(2))
        if shown is not None:
            # 往后遍历，只认最后一次真给了时刻的那段。
            last_shown, need_sec = shown, need

    return {
        "matched": matched,
        "usage": usage,
        "usage_app": usage_app,
        "blocked": blocked,
        "blocked_all": blocked_all,
        "country": country,
        "min_interval": last_shown,
        "min_interval_need": need_sec,
        "day_counts": re.findall(r"DayCountAbility: isAbilityMatch:value=(\d+) count=(\d+)", "\n".join(scope)),
        "dispatch_ok": _dispatch_ok(out),
        "dispatch_error": out if not _dispatch_ok(out) else "",
        # 规则到底有没有进评估集合。brain 只加载它 assets/rule/ 里有的规则，
        # 装错构建时这条规则**一行日志都不会打** —— 和「评估了但没给结论」是
        # 完全不同的两件事，报错文案必须分开，否则会被误当成能力判定问题。
        "rule_seen": bool(re.search(rf"ruleId={rule_id}\b", logs)),
        "logs": "\n".join(scope),
    }


# ------------------------------------------------------------ 前置条件 --

def _intent_config_replies(dev: Device) -> set[str]:
    command = "logcat -d -v threadtime -s TACS-CloudIntentDefinitionDownloader:I | tail -40"
    return {line for line in (dev.shell(command) or "").splitlines() if "getIntentDefinition response=" in line}


_CLOUD_MODES = {
    "prod": ("rb_prod", 0, "正式"),
    "test": ("rb_test", 1, "测试"),
}


def _open_cloud_activity(dev: Device) -> None:
    """把 DemoHost 的 CloudActivity 拉到前台并确认焦点真的切过去了。

    为什么不能裸 `am start -n .CloudActivity`：DemoHost 的 MainActivity 已经在同一个
    task 顶上时（warm_demo_host 之后、或上一张卡留下的状态），系统会把 intent 判成
    「已投给当前顶层实例」而不新建 Activity —— am 原文：
      Warning: Activity not started, intent has been delivered to currently running
      top-most instance. / Activity: com.example.tpk.client/.MainActivity
    焦点永远停在 MainActivity，等窗口必然超时（实测出行场景就死在这一步）。
    加 FLAG_ACTIVITY_CLEAR_TOP(0x00008000) 能把已存在的 CloudActivity 提到 task 顶；
    仍然不行就 force-stop 冷启一次再等。
    """
    dev.shell(f"am start -W -f 0x00008000 -n {CLOUD_ACTIVITY}")
    try:
        dev.wait_focus("CloudActivity", timeout=8)
    except UiError:
        dev.shell(f"am force-stop {card_inject.DEMO_HOST_PKG}")
        dev.shell(f"am start -W -n {CLOUD_ACTIVITY}")
        dev.wait_focus("CloudActivity", timeout=8)


def prepare_prod_cloud(dev: Device, r: Runner, *, refresh=False, refresh_on_switch=True) -> None:
    """切到正式云环境并确认设置，再触发卡片事件。"""
    _prepare_cloud(dev, r, "prod", refresh=refresh, refresh_on_switch=refresh_on_switch)


def prepare_test_cloud(dev: Device, r: Runner, *, refresh=False, refresh_on_switch=True) -> None:
    """切到测试云环境并确认设置，再触发卡片事件（仅防偷窥等场景使用）。"""
    _prepare_cloud(dev, r, "test", refresh=refresh, refresh_on_switch=refresh_on_switch)


def _prepare_cloud(dev: Device, r: Runner, mode: str, *, refresh=False, refresh_on_switch=True) -> None:
    """Switch using DemoHost and confirm the setting before publishing a card event."""
    rid, expected, label = _CLOUD_MODES[mode]
    r.step(f"切换并检查{label}环境")
    card_inject.ensure_demo_host(dev, r)
    width, height = _prepare(dev, r)
    _open_cloud_activity(dev)
    nodes = dev.dump()
    option = dev.find_opt(nodes=nodes, rid=rid)
    if option is None:
        dev.swipe(width // 2, height * 35 // 100, width // 2, height * 85 // 100)
        nodes = dev.wait_nodes(rid=rid, timeout=8)
        option = dev.find(nodes=nodes, rid=rid)
    switched = option.attrs.get("checked") != "true"
    if switched:
        dev.tap_node(option)
        nodes = dev.wait_nodes(rid=rid, timeout=8, settle=0.5)
        option = dev.find(nodes=nodes, rid=rid)
    if option.attrs.get("checked") != "true":
        raise UiError(f"原子化模拟器未选中{label}环境，停止触发卡片。")

    env = cloud_environment_type(dev)
    if switched and env not in (expected, None):
        for _ in range(3):
            r.check()
            time.sleep(0.5)
            env = cloud_environment_type(dev)
            if env == expected:
                break
    if env is not None and env != expected:
        raise UiError(f"原子化模拟器已选中{label}环境，但云环境接口仍返回 {env}，停止触发卡片。")
    if env is None:
        r.log(f"云环境接口未提供可读状态，已从原子化模拟器核对{label}环境选中状态")
    r.ok(f"{label}环境已确认")

    if refresh or (switched and refresh_on_switch):
        r.step(f"请求刷新{label}环境的 TCS 配置和云端数据")
        before = _intent_config_replies(dev)
        insets = dev.shell_timeout("dumpsys window displays", timeout=3)
        nav = re.search(r"type=navigationBars frame=\[0,(\d+)\]\[\d+,(\d+)\] visible=true",
                        insets if isinstance(insets, str) else "")
        usable_bottom = int(nav[1]) if nav and int(nav[2]) == height else height * 94 // 100
        for rid in ("btn_update_tcs_config", "btn_update_tcs_cloud_data"):
            r.check()
            node = dev.find_opt(nodes=nodes, rid=rid)
            if node is None or node.center[1] >= usable_bottom:
                dev.swipe(width // 2, height * 85 // 100, width // 2, height * 35 // 100)
                nodes = dev.wait_nodes(rid=rid, timeout=8, settle=0.3)
                node = dev.find(nodes=nodes, rid=rid)
            if node.center[1] >= usable_bottom:
                raise UiError(f"更新按钮仍在系统导航栏内，无法刷新{label}配置。")
            dev.tap_node(node)
            time.sleep(0.4)
        for _ in range(8):
            r.check()
            replies = _intent_config_replies(dev) - before
            if replies:
                if any("IntentDefinitionResponse(code=0," in line for line in replies):
                    r.ok(f"已收到{label}环境意图定义配置的回复")
                else:
                    r.log("已收到意图定义回复，本次刷新未报告成功")
                break
            time.sleep(1)
        else:
            r.log("云端配置刷新已提交，等待期间未读到意图定义回复")
    dev.key(KEY_HOME)


def _country_is_cn(dev: Device) -> bool:
    oobe = dev.shell("getprop persist.tr_oobe.country").strip()
    if oobe.upper() == "CN":
        return True
    # OOBE 国家不可写（setprop 会失败），但厂商留了调试页写 mock 国家码，
    # 这个值会被 DeviceInfoHelper.getCountry() 优先读走。
    probe = _fire_probe(dev, "com.autonavi.minimap", "10057", settle=2.5)
    return probe["country"] == "CN"


def _mock_country_of(dev: Device) -> str:
    """读厂商调试页写进 com.example.tpk.client 的 mock 国家码（没写就是空串）。

    写的是 SharedPreferences（DEV_OPTIONS_PREFS_NAME.xml 里的 KEY_MOCK_COUNTRY_CODE），
    DeviceInfoHelper.getCountry() 会优先取它而不是 persist.tr_oobe.country。
    """
    try:
        out = dev.shell("run-as com.example.tpk.client cat "
                        "shared_prefs/DEV_OPTIONS_PREFS_NAME.xml")
    except Exception:
        return ""
    m = re.search(r'KEY_MOCK_COUNTRY_CODE"\s*>\s*([^<]*)<', out or "")
    return (m.group(1) if m else "").strip().upper()


def ensure_mock_country(dev: Device, r: Runner, country: str,
                        *, restart_brain: bool = True) -> bool:
    """让 brain 看到的国家是 ``country``，否则按国家/包限定的规则全都会 match=false。

    生活组七张卡（导航/音乐/视频/听书）靠 ability 29 CountryArea=CN；一键打车
    （TAXI 10011）不靠 ability 29，但 ability 9 AppSuggestAbility 的 extra.limit
    给 com.yandex.yango 写了 country=["PK"]，出厂 NG 的设备同样会被直接拒掉。
    真机的 OOBE 国家读的是 ``persist.tr_oobe.country``（出厂 NG），该属性不可写；
    厂商在 com.example.tpk.client 的「调试功能」页留了 Mock 国家码入口，写进
    SharedPreferences（DEV_OPTIONS_PREFS_NAME），由 DeviceInfoHelper 优先读。
    关键：这个值有静态缓存，**写完必须重启 brain 进程**才会生效。
    """
    want = (country or "").strip().upper()
    if not want:
        return False
    oobe = dev.shell("getprop persist.tr_oobe.country").strip().upper()
    if oobe == want:
        return True
    current = _mock_country_of(dev)
    if current == want:
        r.log(f"mock 国家码已经是 {want}（OOBE 是 {oobe or '空'}），不用再改调试页")
    else:
        r.log(f"当前 OOBE 国家 {oobe or '空'} / mock 国家码 {current or '空'}，"
              f"这张卡需要 {want} —— 用厂商调试页设成 {want}")
        # 调试页在 DemoHost 里，没装就点不出来（顺带保证直投通道也在）
        card_inject.ensure_demo_host(dev, r)
        # 这个页面默认横屏，转竖屏后控件更好点，也方便人工复核
        dev.shell("settings put system accelerometer_rotation 0")
        dev.shell("settings put system user_rotation 0")
        try:
            _open_cloud_activity(dev)
        except UiError as exc:
            r.log(f"警告：原子化模拟器调试页没能打开（{exc}），跳过。")
            return False
        try:
            node = dev.wait_node(rid="et_mock_country", timeout=12)
        except UiError:
            node = None
        if node is None:
            r.log(f"警告：调试页里没找到 Mock国家码 输入框（rid=et_mock_country），跳过。"
                  f"国家不是 {want} 时相关卡片不会出卡。")
            return False
        from app.scenarios.scenario_power_outage_171 import _set_field
        _set_field(dev, "et_mock_country", want)
        try:
            save = dev.wait_node(rid="btn_save_dev_options", timeout=8)
        except UiError:
            save = None
        if save is None:
            r.log("警告：调试页里没找到「设置MOCK属性」按钮，mock 国家码没写进去。")
            return False
        dev.tap_node(save)
        time.sleep(0.8)
        r.ok(f"mock 国家码已设为 {want}（重启 brain 生效）")

    if not restart_brain:
        dev.key(KEY_HOME)
        time.sleep(0.5)
        return True
    dev.shell(f"am force-stop {BRAIN_PKG}")
    time.sleep(6)
    dev.key(KEY_HOME)
    time.sleep(1.0)
    return True


def ensure_country_cn(dev: Device, r: Runner) -> bool:
    """让 brain 看到的国家是 CN，否则生活组这几张卡全都过不了 ability 29。"""
    if _country_is_cn(dev):
        return True
    return ensure_mock_country(dev, r, "CN")


def _install_from_share(dev: Device, r: Runner, package: str,
                        path: Path) -> bool:
    """把盘上的一个包（APK 或 XAPK）装进设备，装完复核 ``pm path``。"""
    libs = apk_share.abi_of(path)
    dev_abis = apk_share.device_abis(dev)
    if libs and dev_abis and not (set(libs) & set(dev_abis)):
        raise UiError(f"{path.name} 只有 {sorted(libs)}，设备只支持 {list(dev_abis)}；"
                      "请补充匹配架构的完整安装包，未安装或清理任何应用数据。")

    size = path.stat().st_size
    mods = apk_share.xapk_modules(path) if apk_share.is_xapk(path) else []
    if mods:
        r.step(f"安装 {path.name}（XAPK，{len(mods)} 个分包，{size} 字节）")
        tmp = tempfile.mkdtemp(prefix="xapk_")
        try:
            with zipfile.ZipFile(path) as zf:
                for name in mods:
                    zf.extract(name, tmp)
            files = [str(Path(tmp) / n) for n in mods]
            rc, out = _adb(dev, "install-multiple", "-r", "-t", "-d", *files)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        r.step(f"安装 {path.name}（{size} 字节）")
        # 先完整下载到本机再交给 adb，避免直接从 UNC 流式安装卡住；不改手机缓存。
        with tempfile.TemporaryDirectory(prefix="card_apk_") as download_dir:
            local = Path(download_dir) / path.name
            r.log(f"下载指定应用安装包：{path.name}")
            shutil.copyfile(path, local)
            if apk_share.package_of(local) != package:
                raise UiError(f"安装包包名不匹配，停止安装：需要 {package}")
            with zipfile.ZipFile(local) as zf:
                if zf.testzip() is not None:
                    raise UiError("安装包下载不完整，停止安装")
                strings, _ = apk_share._string_pool(zf.read("AndroidManifest.xml"), 8)
                if "preloaded-stub" in (strings or []):
                    raise UiError("该安装包是预装占位包，不能作为完整客户端安装")
            rc, out = _adb(dev, "install", "-r", "-t", "-d", str(local))

    if not _pkg_installed(dev, package):
        raise UiError(
            f"安装 {path.name} 失败（rc={rc}）：{out.strip()[:400]}\n"
            f"包名：{package}；路径：{path}"
        )
    r.ok(f"安装成功：{package}")
    return True


def _ensure_installed(dev: Device, r: Runner, info: dict,
                     app: str | None = None) -> str:
    """保证规则要的那个 App 在设备上，返回最终用的包名。

    ``app`` 是用户显式指定的包名（表单里选的）。没装时不直接报错，而是
    **按包名去盘上找同名安装包**（共享盘 + 本地 ``apks/``）再装 —— 这正是
    「选了网易云就该下载安装它」这条诉求的实现点。

    没给 ``app`` 时先按 ``prefer`` 挑国内 App（已装优先），再退回
    ``info["app"]``。``prefer`` 这一层是为了修一个真实事故：音乐卡原来写死
    ``app=com.google.android.apps.youtube.music`` 并且「已装就直接用」，
    国内手机上 YouTube Music 通常也装着，于是白名单里用户真正在用的
    网易云/酷狗/酷我永远选不到，卡片推荐的是一个打不开的 App。

    注意：卡片点击后跳转到哪个 App，取决于**触发时 app_list 里传的包名**
    （实测 brain 会按它决定 START 的 cmp，TPK 里的 packageName 不生效）。
    所以这里必须让「真正被触发的那个包」和用户选的一致。
    """
    if app:
        if _pkg_installed(dev, app):
            r.ok(f"按指定用：{app}")
            return app
        r.step(f"指定的 {app} 没装，去共享盘找安装包")
        path = apk_share.find(app)
        if path is None:
            known = apk_share.available()
            raise UiError(
                f"指定的包名没装：{app}，盘上也没找到它的安装包。\n"
                f"找过这两个目录：\n  {apk_share.SHARE_DIR}\n  {apk_share.LOCAL_DIR}\n"
                f"现在能认出来的包：\n  "
                + ("\n  ".join(known) if known else "（一个都没认出来）")
                + f"\n把 {app} 的安装包（.apk/.xapk）放进上面任一个目录再跑，"
                f"或者换个已装的 App。"
            )
        r.log(f"找到安装包：{path}")
        _install_from_share(dev, r, app, path)
        return app

    # 自动模式要守住「优先」这个词。原来的顺序是「prefer 里有已装的才用，
    # 一个都没装就直接退回 info["app"]」—— 而 info["app"] 通常是 YouTube
    # Music，国内机器上它往往恰好装着，于是白名单里用户真在用的 App 永远选
    # 不到，卡片点开跳的还是 YouTube Music（这正是用户报障的现象）。
    # 现在把「盘上有包就装」插在「退回兜底」之前：
    #   已装的 prefer → 盘上有包的 prefer → 已装的兜底 → 已装的 alt → 报错
    prefer = list(info.get("prefer") or ())
    # 只有 prefer 配得上「盘上有包就装」—— 它是「希望卡片跳哪个 App」的白名单。
    # alt_apps 是「主包没装时的退路」，只在**已经装着**时复用（见本函数末尾那个
    # 循环），绝不能拿来触发安装。混进来过一次真实事故：高德通勤卡 prefer 为空，
    # 但 alt_apps 写了百度/腾讯，于是点「高德通勤」会去盘上装百度地图，再用
    # com.baidu.BaiduMap 发 AppSuggestEvent —— 10057 的 ability 9 白名单只有
    # com.autonavi.minimap，装了也过不了，出不了卡。
    cands = prefer

    for alt in prefer:
        if _pkg_installed(dev, alt):
            r.ok(f"优先用白名单里已装的 {alt}")
            return alt

    # 扫一遍盘就够了：apk_share.find 每次都重扫（1~2 秒），循环里调用会白等。
    # cands 为空（如听书卡）时连扫都不扫，别给跑得通的场景平白加两秒。
    on_disk = apk_share.scan() if cands else {}
    for cand in cands:
        apk_path = on_disk.get(cand)
        if apk_path is not None:
            r.log(f"优先项 {cand} 没装，但盘上有包 —— 先装它再出卡"
                  f"（这张卡点开跳的就是它）")
            _install_from_share(dev, r, cand, apk_path)
            return cand

    app = info["app"]
    if _pkg_installed(dev, app):
        if prefer:
            # 一定要说清楚「为什么最后还是它」：用户看到卡片跳的是 YouTube
            # 会以为选包逻辑没生效，实际是 prefer 里那些一个都没装、盘上
            # 也没有安装包。不把这段讲出来，等于把前面一整套 prefer 白做。
            r.log(
                f"优先用的 {' / '.join(prefer)} 一个都没装，"
                f"盘上也没有它们的安装包 —— 只能退回已装的 {app}。"
                f"想让它用国内 App：先在设备上装好，或把安装包放进共享盘。"
            )
        r.ok(f"改用已装的 {app}" if prefer else f"已安装：{app}")
        return app

    # 规则的主包也可能只是“已被安装包扫描器识别”，但尚未装进当前设备。
    # 之前这里只扫描/尝试 alt_apps，导致高德 APK 明明在共享盘、错误信息里也
    # 明明列出 com.autonavi.minimap，却仍直接报“没有安装”。主包有同名 APK 时
    # 应和显式选包一样自动安装，再继续走规则。
    app_path = on_disk.get(app) if on_disk else None
    if app_path is None:
        app_path = apk_share.find(app)
    if app_path is not None:
        r.log(f"{app} 尚未安装，但已找到同名安装包 —— 先安装再触发")
        _install_from_share(dev, r, app, app_path)
        return app

    for alt in info.get("alt_apps") or ():
        if _pkg_installed(dev, alt):
            r.log(f"{app} 没装，但白名单里的 {alt} 已装 —— 用它触发同一条规则")
            r.ok(f"改用 {alt}")
            return alt

    apk = info.get("apk")
    if not apk:
        known = apk_share.available()
        raise UiError(
            f"{app} 没有安装，白名单里其它包也没装，盘上还找不到它们的安装包。\n"
            f"找过这两个目录：\n  {apk_share.SHARE_DIR}\n  {apk_share.LOCAL_DIR}\n"
            f"现在能认出来的包：\n  "
            + ("\n  ".join(known) if known else "（一个都没认出来）")
            + f"\n把安装包（.apk/.xapk）放进上面任一个目录再跑，"
            f"或者在表单里显式选一个已装的 App。"
        )
    path = Path(apk)
    if not path.is_file():
        raise UiError(f"安装包不在：{apk}（网络共享路径不可达？）")
    _install_from_share(dev, r, app, path)
    return app


def _in_window(info: dict, hour: int, minute: int) -> bool:
    win = info.get("window")
    if not win:
        return True
    cur = hour * 60 + minute
    for i in range(0, len(win), 2):
        start = win[i][0] * 60 + win[i][1]
        end = win[i + 1][0] * 60 + win[i + 1][1]
        if start <= cur < end or (not info.get("weekday_only") and cur == end):
            return True
    return False


def _target_time(info: dict, hour, minute, dev: Device, r: Runner):
    """算出该把系统时间调到哪一天几点。

    要求是工作日、且落在规则的时间窗内；调用方给的时刻不满足时自动挪到
    当天第一个窗口的起点 + 30 分钟（留点余量，避免边界抖动）。
    """
    import datetime as dt

    today = device_date(dev)
    win = info.get("window")
    if win:
        pairs = [(win[i], win[i + 1]) for i in range(0, len(win), 2)]
        h, m = pairs[0][0][0], pairs[0][0][1] + 30
        if m >= 60:
            h, m = h + 1, m - 60
    else:
        now_h = hour if hour is not None else 12
        now_m = minute if minute is not None else 0
        h, m = now_h, now_m

    if hour is not None and minute is not None:
        want_h, want_m = int(hour), int(minute)
        if _in_window(info, want_h, want_m) and win:
            h, m = want_h, want_m
        elif not win:
            h, m = want_h, want_m
        else:
            r.log(f"给的 {want_h:02d}:{want_m:02d} 不在规则时间窗内，改用 {h:02d}:{m:02d}")

    day = today
    if info.get("weekday_only"):
        # 周一到周五（python 的 weekday：周一=0）
        for _ in range(8):
            if day.weekday() < 5:
                break
            day += dt.timedelta(days=1)
        if day != today:
            r.log(f"规则只认工作日，日期从 {today} 推到 {day}")
    return day, int(h), int(m)


def _accumulate(dev: Device, r: Runner, info: dict, usage_ms: int | None,
                accum_min: int = 0) -> int:
    """把目标 App 的前台时长攒到门槛之上，返回最后观察到的 usage。

    为什么不能跳系统时间：brain 的 AppUsageCollector 按**真实会话时长**累加，
    实测 set-time 之后 usage 完全不动。只能真等。

    为什么结尾要按 HOME：会话是在 App 失焦时结算的。保持前台不切走时，
    brain 里一直是上一次结算的旧值（实测卡在 19468 二十多分钟不动）。
    """
    need_ms = int(info.get("need_usage_min") or 0) * 60000
    if accum_min:
        seconds = accum_min * 60
    else:
        gap = max(0, need_ms - (usage_ms or 0))
        seconds = int(gap / 1000) + 90  # 多给 90 秒余量
    if seconds <= 0:
        return usage_ms or 0

    app = info["app"]
    r.step(f"保持 {app} 前台 {seconds // 60} 分 {seconds % 60} 秒（攒前台时长）")
    deadline = time.monotonic() + seconds
    relaunch = 0
    while True:
        r.check()
        left = deadline - time.monotonic()
        if left <= 0:
            break
        focus = dev.focus() or ""
        if app not in focus:
            if relaunch < 12:
                relaunch += 1
                dev.shell(
                    f"monkey -p {app} -c android.intent.category.LAUNCHER 1"
                )
                time.sleep(2.0)
        r.tick(max(1, int(round(left))))
        time.sleep(min(5.0, max(1.0, left)))

    # 关键：让 App 失焦，brain 才会结算这一轮会话。
    dev.key(KEY_HOME)
    time.sleep(1.5)
    r.ok("已回桌面（brain 在这时才结算前台会话）")

    if info.get("trigger") == "headset" or app == "com.tencent.qqmusic":
        return usage_ms or 0  # 由主循环重新校验耳机并投递，避免重复触发。
    probe = _fire_probe(dev, app, info["rule_id"])
    return probe["usage"] or 0


def _jump_next_day(dev: Device, r: Runner, info: dict, day, hh: int,
                   mm: int):
    """把系统日期往后推一天（能力 22 DayCount 是按自然日计数的）。

    规则里的 22 是 EQUAL "2"，日志里 ``value=2 count=0`` —— count 是当天已经
    出过几次。当天用满以后只能换一天，跳时间不会影响 usage（26 的
    day_limit=7 是滚动窗口，前一天的时长还算数）。
    """
    import datetime as dt

    nxt = day + dt.timedelta(days=1)
    if info.get("weekday_only"):
        for _ in range(8):
            if nxt.weekday() < 5:
                break
            nxt += dt.timedelta(days=1)
    if info["rule_id"] in ("10043", "10102", "10044"):
        target = next_available_time(info, dt.datetime.combine(nxt, dt.time()))
        nxt, hh, mm = target.date(), target.hour, target.minute
    r.step(f"当天出卡次数已满，系统日期推到 {nxt}")
    set_system_datetime(dev, r, nxt, hh, mm)
    return nxt


def _stop_playback(dev: Device, r: Runner) -> None:
    """能力 57 要求当前没有播放音视频；按暂停媒体键兜底。"""
    r.step("暂停当前播放（能力 57 要求没有在播）")
    dev.shell("input keyevent KEYCODE_MEDIA_PAUSE")
    time.sleep(1.0)
    dev.shell("input keyevent KEYCODE_MEDIA_STOP")


def _wants_stop_playback(value) -> bool:
    """前端「播放中怎么办」参数：默认不替用户暂停正在播放的视频。"""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in (
        "1", "true", "yes", "auto", "stop", "pause")


def _stop_playback_choice(card: str, value) -> bool:
    """能力 57 被拦下时要不要替用户暂停播放。

    视频卡默认不暂停：PD 规定播放中不出卡，发媒体键会把用户的小窗视频关掉，
    所以只把拦截原因报出来。其它卡保持既有的「自动暂停后重试」行为。
    """
    if value in (None, ""):
        value = "" if card == "video" else "auto"
    return _wants_stop_playback(value)


def _handle_blocker(dev: Device, r: Runner, info: dict, probe: dict,
                    day, hh: int, mm: int, accum_min: int) -> tuple:
    """针对这一轮的失败能力做对应的补救，返回 (day, did_something)。

    能力编号 → 处理方式（都在真机上踩过一遍）：
      9   推荐列表没被采纳 —— 换包名也没用，直接上报
      13  App 没装 —— 已在 _ensure_installed 里处理过
      18  耳机没连 —— 投 HEADSET_PLUG
      21  距上次出卡不足最小间隔 —— 把时钟推到「上次出卡 + 间隔」之后
      22  当天次数已满 —— 日期推到下一天
      26  前台时长不够 —— 保持前台攒时长（唯一必须真等的一步）
      29  国家不是 CN —— mock 国家码
      57  正在播放 —— 默认直接上报（不打断播放），参数授权时才暂停
      63  语言不是中文 —— 上报
    """
    blocked = probe["blocked"]
    if blocked == "26":
        usage = probe["usage"] or 0
        need_ms = int(info.get("need_usage_min") or 0) * 60000
        if accum_min or usage < need_ms:
            _accumulate(dev, r, info, usage, accum_min)
            return day, True
        return day, False

    if blocked == "22":
        return _jump_next_day(dev, r, info, day, hh, mm), True

    if blocked == "18":
        if info.get("need_headset"):
            return day, False  # 已按物理耳机投递，保留原规则的拒绝结果。
        # 两条分支方向相反，别发错：
        #   need_headset=True  → 规则要 CONTAIN ["1","2"]，得模拟插入
        #   need_headset=False → 规则要 CONTAIN ["0"]，得模拟拔出
        plugged = 1 if info.get("need_headset") else 0
        r.step(f"模拟{'插入' if plugged else '拔出'}耳机"
               f"（HEADSET_PLUG state={plugged} type=1）")
        out = _dispatch(dev, "HEADSET_PLUG", {"state": plugged, "type": 1})
        r.log(out.strip()[:160] or "（无输出）")
        time.sleep(1.5)
        return day, True

    if blocked == "29":
        if info.get("preserve_frequency"):
            return day, False  # 国家设置生效需重启 brain，保留频控时不能自动执行。
        ensure_country_cn(dev, r)
        return day, True

    if blocked == "57":
        # PD 规定播放中不出卡。默认只上报、不碰用户的播放（发媒体键会把小窗
        # 视频关掉）；用户显式选了「自动暂停播放后出卡」才暂停并重试。
        if not _wants_stop_playback(info.get("stop_playback")):
            raise UiError(
                f"规则 {info.get('rule_id', '')} 被能力 57 拦下：手机正在播放音视频，"
                "PD 规定播放中不出卡，本次没有暂停你的视频。"
                "需要出卡请先手动暂停播放，或在参数「播放中怎么办」里选"
                "「自动暂停播放后出卡」。")
        _stop_playback(dev, r)
        return day, True

    if blocked == "21":
        if info["rule_id"] == "10044":
            return day, False  # QQ 习惯规则没有能力 21，不能套用其它卡的冷却。
        # 距上次出卡的最小间隔不够。判断依据是 brain 记的绝对时刻，
        # 只能往前拨时钟越过它（详见 _bump_clock_for_interval 顶部的注释）。
        new_day = _bump_clock_for_interval(dev, r, info, probe)
        if new_day is None:
            return day, False
        return new_day, True

    return day, False


# --------------------------------------------------------------- 盯卡 --

class _VideoTemplateMissing(UiError):
    pass


def _video_renderer_failure(dev: Device) -> UiError | None:
    """Read the video renderer's decision from the current probe's log window."""
    output = dev.shell("logcat -d -v brief -s TACS-ServiceDispatchManager:I") or ""
    for line in reversed(output.splitlines()):
        if f"intentId={VIDEO_INTENT}" not in line:
            continue
        if "filter by service not found" in line:
            return _VideoTemplateMissing(
                f"规则 10102 已下发视频建议，但原子卡片服务缺少视频模板（服务 {VIDEO_TPK_SERVICE}）。"
            )
        if "filter by intentDefinition" in line:
            return UiError("规则 10102 已下发视频建议，但原子卡片服务缺少视频意图定义。")
    return None


def _commute_renderer_failure(dev: Device, card: str, info: dict) -> UiError | None:
    """规则通过后，识别目标卡片意图被卡片服务拒绝的情况。"""
    intent = ("transsion.intent.aitips.AITIPS_Ximalaya_Audiobook_Widget"
              if card == "audiobook" else COMMUTE_INTENTS[card])
    output = dev.shell_timeout(
        "logcat -d -v brief -s TACS-ServiceDispatchManager:I", timeout=5) or ""
    for line in reversed(output.splitlines()):
        if intent not in line:
            continue
        if "filter by intentDefinition" in line:
            return UiError(
                f"{info['label']}规则 {info['rule_id']} 已通过，但原子卡片服务缺少可用的意图定义 "
                f"{intent} （filter by intentDefinition），已拒绝渲染。"
                "保留设备时间、缓存和频控；请检查该设备的 TCS 意图定义配置。"
            )
    return None


def _card_visible(dev: Device, card: str, info: dict, r: Runner):
    if card in COMMUTE_CARDS:
        import datetime as dt
        now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        if next_commute_time(now) != now:
            r.log("当前不在 PD 工作日通勤窗口，不将残留卡片判为触发成功")
            return None
    keywords = CARD_KEYWORDS.get(card) or (info["app"],)
    hit = card_probe.find_card_fast(dev, keywords, log=r.log,
                                    flips=8 if card == "audiobook" or card in COMMUTE_CARDS else card_probe.FAST_FLIPS)
    if hit is not None and card in COMMUTE_CARDS:
        now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        if next_commute_time(now) != now:
            return None
        # RemoteViews 的控件属于桌面宿主，不能从 dump 节点的 package 推断地图包名。
        # 排除卡面明确写着其它地图品牌的候选，不点击卡片。
        other_brands = {
            "navi": ("腾讯地图", "Tencent Maps", "Tencent Map", "百度地图", "Baidu Maps", "Baidu Map"),
            "tencent_navi": ("高德地图", "Amap", "百度地图", "Baidu Maps", "Baidu Map"),
            "baidu_navi": ("高德地图", "Amap", "腾讯地图", "Tencent Maps", "Tencent Map"),
        }
        if any(brand.casefold() in text.casefold() for text in hit.texts
               for brand in other_brands[card]):
            r.log("卡面显示其它地图品牌，继续寻找目标通勤卡")
            return None
    if hit is not None:
        r.log(f"桌面已出现卡片：「{hit.text}」（关键词 {hit.keyword}）")
    return hit


def _recover_qqmusic(dev, r, *, before_clock_change=False):
    r.check()
    r.step("保持手机时间，刷新桌面复查 QQ 音乐卡片")
    dev.restart_launcher()
    for _ in range(4):
        r.check()
        time.sleep(1)
    seen = []
    hit = card_probe.find_card_fast(dev, QQMUSIC_KEYWORDS, log=r.log,
                                    flips=8, stop_on_repeat=False, last_texts=seen,
                                    require_complete=before_clock_change)
    if before_clock_change and not hit and not seen:
        raise UiError("桌面复查未读到有效卡片内容，无法确认 QQ 音乐卡片是否存在，保留当前时间")
    return hit


def _watch_card(dev: Device, r: Runner, card: str, info: dict,
                window_sec: int = CHECK_WINDOW_SEC):
    deadline = time.monotonic() + window_sec
    while True:
        r.check()
        if card == "video":
            failure = _video_renderer_failure(dev)
            if failure:
                raise failure
        if card in COMMUTE_CARDS or card == "audiobook":
            failure = _commute_renderer_failure(dev, card, info)
            if failure:
                raise failure
        hit = _card_visible(dev, card, info, r)
        if hit is not None:
            return hit
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        r.tick(max(1, int(round(left))))
        if left > 1.2:
            time.sleep(min(0.4, left - 1.0))


def _watch_video_card(dev: Device, r: Runner, info: dict, wait_sec: int):
    try:
        return _watch_card(dev, r, "video", info, wait_sec), False
    except _VideoTemplateMissing as failure:
        r.log(str(failure))

    r.step("自动恢复视频模板：清除原子感知和原子卡片服务的本地数据")
    for package in (BRAIN_PKG, ATOMIC_CORE_PKG):
        r.check()
        output = (dev.shell_timeout(f"pm clear {package}", timeout=30) or "").strip()
        if "Success" not in output.splitlines():
            raise UiError(f"视频模板自动恢复失败：清除 {package} 未确认成功（{output or '无响应'}）。")
        r.log(f"pm clear {package} → Success")

    r.step(f"等待原子卡片服务重新加载视频模板 {VIDEO_TPK_SERVICE}")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        r.check()
        logs = dev.shell_timeout("logcat -d -v brief -s TACS-DownloadManager:I", timeout=3) or ""
        if f"copyTpkThenUpdatePackageInfo: insert, tpkPackageInfo=TpkPackageInfo(serviceId={VIDEO_TPK_SERVICE}," in logs:
            r.log(f"视频模板 {VIDEO_TPK_SERVICE} 已重新登记")
            break
        time.sleep(1)

    r.step("自动重试通用视频卡（规则 10102）")
    probe = _fire_probe(dev, info["app"], info["rule_id"])
    if not probe["matched"]:
        raise UiError(f"自动恢复后重试失败。{_brief_blocked(info, probe['blocked'], probe)}")
    try:
        hit = _watch_card(dev, r, "video", info, wait_sec)
    except _VideoTemplateMissing as failure:
        raise UiError(f"自动恢复后重试仍未找到视频模板。{failure}") from failure
    if hit is None:
        raise UiError("自动恢复后规则 10102 已通过，但重试未识别到通用视频卡。")
    return hit, True


def _brief_blocked(info: dict, blocked: str | None, probe: dict) -> str:
    """把「没出卡」翻译成人话：卡在哪个能力上、该怎么处理。"""
    if blocked is None:
        if not probe["dispatch_ok"]:
            detail = str(probe.get("dispatch_error") or "").strip()
            suffix = f" 原始返回：{detail[:240]}" if detail else ""
            return ("事件未投递成功：RuleMockService 调用被系统拒绝或不可用。"
                    "已自动预热并重试；请确认 DemoHost 已安装且服务已注册。" + suffix)
        # 规则压根没进评估集合：brain 只加载它 assets/rule/ 里带的规则，装的是
        # 精简构建时这条规则一行日志都不会打。和「评估了但没结论」要分开报，
        # 否则会被当成能力判定问题去查，白费很久（踩过）。
        if not probe.get("rule_seen", True):
            return (
                f"规则 {info['rule_id']} 没进评估集合：系统里的 atomicbrain 是精简"
                "构建，它的 assets/rule 里没有这条规则，所以一行日志都不会打。"
                "用 `adb shell pm uninstall-system-updates com.transsion.atomicbrain` "
                "回退到系统预装版，重启 brain 后重试。"
                "（别用 pm clear 清 brain 的库，那会把这批规则一起清掉，更难查。）"
            )
        return "规则没有给出判定结果，日志里既没有 match 也没有 not match。"

    hints = {
        "9": "推荐列表没被采纳（AppSuggest 能力）—— 建议列表里的包名要精确等于规则白名单里的那个。",
        "13": "规则要求的 App 没装（AppInstallCheck）。",
        "18": "耳机状态不对（HeadsetPlug）—— 插耳机 / 蓝牙的分支要求不同。",
        "19": "当前时段的常用 App 记录未达标（AppUsagePeriod）。请在该时段使用目标音乐 App 积累使用记录后重试。",
        "21": "距上次出卡还没满最小间隔（MinTimeInterval）。这个时刻记在 brain "
              "自己的库里，把系统时间调回去并不会让它变小 —— 只能把时钟往前"
              "越过「上次出卡 + 间隔」。",
        "22": "今天已经出过这张卡了（DayCount，每天有次数上限）。",
        "26": "前台时长不够（AppUsageTime，要最近 7 天累计满 30 分钟）。",
        "29": ("国家不是 CN（CountryArea）；请先准备对应测试环境，本轮不重启原子服务以保留频控。"
               if info.get("preserve_frequency") else "国家不是 CN（CountryArea）—— 需要 mock 国家码为 CN 并重启 brain。"),
        "57": "当前正在播放音视频（MediaPlaying），要停下才出卡。",
        "63": "系统语言不是中文（Language）。",
    }
    return f"规则 {info['rule_id']} 卡在能力 {blocked}：{hints.get(blocked, '未知能力')}"


def _require_selected_music_app(app: str, probe: dict) -> None:
    """带耳机规则由固件的使用习惯选包，不能把别的 App 出卡算作指定包成功。"""
    if probe.get("usage_app") == app:
        return
    actual = probe.get("usage_app") or "未记录"
    raise UiError(
        f"带耳机规则 10042 根据设备当前时段的使用习惯选择了 {actual}，"
        f"没有选中指定的 {app}；本次不将其他应用的卡片计作成功。"
        "请在当前时段实际使用目标应用后重试，或断开耳机并选「不带耳机」"
        "通过规则 10043 指定应用。"
    )


# ------------------------------------------------------- 点卡落点校验 --
#
# 「卡片点开后跳到哪个 App」由 brain 按触发时 app_list 里传的包名推断（见
# README「卡片点开后跳到哪个 App」一节），所以正常情况必然等于用户选的 App。
# 但 CO7 实测：「带耳机 + 酷狗」通过规则 10042 后，卡片图是酷狗，点开却起的是
# YouTube Music —— 只核对规则日志（AppUsagePeriod 的 usage_app）不够，必须在
# 真机上点一次卡，看最终前台起的是谁。不一致就明确报错，绝不把跳错的卡记成功。

# 只有媒体卡需要点卡核对落点。通勤卡出卡后保持卡面，不自动点击。
CLICK_TARGET_CARDS = MEDIA_CARDS

# 点卡后 splash / 引导页 / scheme 中转都要时间，轮询到出现非桌面窗口为止。
CLICK_TARGET_TIMEOUT_SEC = 12.0
CLICK_TARGET_POLL_SEC = 0.5
# 先看到别的 App 时再多等这么久，排除「闪屏 / 中转页」被当成落点。
CLICK_TARGET_SETTLE_SEC = 2.5

# 这些窗口出现不代表「点卡真的打开了应用」：桌面本身、下拉通知栏、权限弹窗。
_NON_APP_FOCUS = ("com.transsion.launcher3", "com.android.systemui",
                  "com.android.permissioncontroller", "android")
_ACT_START_RE = re.compile(r"START u\d+ \{[^}]*cmp=([\w.]+)/")
_FOCUS_PKG_RE = re.compile(r"^([A-Za-z][\w.]*)/")


def _is_app_focus(package: str) -> bool:
    if not package:
        return False
    return not any(package == p or package.startswith(p + ".") for p in _NON_APP_FOCUS)


def _focus_package(dev: Device) -> str:
    """当前焦点窗口的包名（约 0.17s）。"""
    focus, _keyguard = dev.window_info()
    focus = (focus or "").strip()
    matched = _FOCUS_PKG_RE.match(focus)
    if matched:
        return matched.group(1)
    # mCurrentFocus 偶尔只剩 Window{...} 包装，退一步从窗口标题里抠包名。
    matched = re.search(r"\bu0 ([\w.]+)/", focus)
    return matched.group(1) if matched else ""


def _started_packages(dev: Device) -> list[str]:
    """本次点卡期间 ActivityTaskManager 记下的 START 目标包名。"""
    output = dev.shell_timeout(
        "logcat -d -v brief -s ActivityTaskManager:I", timeout=5) or ""
    return _ACT_START_RE.findall(output)


def _verify_click_target(dev: Device, r: Runner, hit, info: dict,
                         card: str = "") -> str | None:
    """点开卡片，确认真的跳到了选定的 App，返回实际前台包名（拿不到返回 None）。

    调用点在入库（r.confirm()）**之后**：入库要的是「卡片出现那一刻」的桌面
    截图，先点卡会把手机带进 App、卡片也可能被消费掉。落点不对时仍然抛错让整轮
    判失败，只是卡片图已经入库 —— 卡片本身没问题，有问题的是它点开跳去的应用。
    点完一律按 HOME 回桌面，把手机还给场景。
    """
    app = info["app"]
    # 必须先重新量一次卡片框：入库那一步会来回切窗口、翻轮播，几秒前
    # hit.box 的坐标很可能已经对不上当前屏幕（实测点空 → 什么都没打开，
    # 被误判成「没有前台变化」）。认不到就沿用旧框，再不行才放弃。
    box = None
    keywords = CARD_KEYWORDS.get(card) or (info.get("app"),)
    try:
        fresh = card_probe.find_card_fast(dev, keywords, log=r.log)
    except Exception:  # noqa: BLE001 —— 量不到就退回旧框，不能让取证拖垮校验
        fresh = None
    if fresh is not None and fresh.box is not None:
        box = fresh.box
    elif hit is not None and hit.box is not None:
        box = hit.box
    if box is None:
        r.log("没量到卡片框，跳过点卡落点校验")
        return None
    x1, y1, x2, y2 = box
    # 卡片框是正方形，中心落在卡片主体上（实测点中心就能触发 cardClick）。
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    r.step(f"点开卡片，确认跳转到 {app}")
    dev.shell("logcat -c")
    dev.tap(cx, cy)
    # 轮询到出现非桌面窗口为止。看到目标 App 立刻收工；先看到别的 App（闪屏 /
    # scheme 中转）再多等 CLICK_TARGET_SETTLE_SEC，确认它不是一闪而过的跳板。
    deadline = time.monotonic() + CLICK_TARGET_TIMEOUT_SEC
    seen: list[str] = []
    last_new = 0.0
    while time.monotonic() < deadline:
        r.check()
        try:
            focus_pkg = _focus_package(dev)
        except UiError:
            focus_pkg = ""
        if _is_app_focus(focus_pkg) and focus_pkg not in seen:
            seen.append(focus_pkg)
            last_new = time.monotonic()
            if focus_pkg == app:
                break
        if seen and time.monotonic() - last_new >= CLICK_TARGET_SETTLE_SEC:
            break
        time.sleep(CLICK_TARGET_POLL_SEC)
    started = [p for p in _started_packages(dev) if _is_app_focus(p)]
    if app in seen:
        actual = app
    elif seen:
        # 最后停住的才是真正的落点（前面的多是闪屏 / 中转）。
        actual = seen[-1]
    else:
        actual = started[0] if started else ""
    # 不管点没点开，先回桌面，别把手机留在别人的 App 里。
    dev.key(KEY_HOME)
    time.sleep(0.8)
    if not actual:
        r.log("点卡后没观察到前台应用变化（卡片点击区或加载太慢），本轮不判定落点")
        return None
    r.log(f"点卡落点为 {actual}"
          f"（ActivityTaskManager：{', '.join(started) or '无 START 日志'}）")
    if actual != app:
        raise UiError(
            f"卡片跳转目标与所选 App 不一致：点开后实际打开的是 {actual}，"
            f"预期 {app}（规则 {info['rule_id']}）。卡片按 {app} 触发，但点击落到了"
            "别的应用，本次不记作成功；请确认该 App 是否被卡片模板或固件替换。"
        )
    return actual


# ----------------------------------------------------------------- run --

def run(dev: Device | None = None, emit=None, *, card: str = "navi",
        hour=None, minute=None, wait_sec: int = CHECK_WINDOW_SEC,
        accum_min: int = 0, pkg: str | None = None, headset: str = "disconnected",
        stop_playback: str | bool = "",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    if card not in CARDS:
        raise UiError(f"未知的卡片：{card}（可选：{', '.join(sorted(CARDS))}）")
    info = CARDS[card]
    if card == "music" and pkg in ("com.kuwo.kwmusic", "cn.kuwo.player"):
        raise UiError("酷我音乐选项已取消，请刷新页面并选择网易云音乐、酷狗音乐或 YouTube Music")

    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    if card in MUSIC_HEADSET_RULES:
        if headset not in ("connected", "disconnected"):
            raise UiError("耳机模式请选择「带耳机」或「不带耳机」。")
        if headset == "connected":
            kind = require_music_headset(dev)
            info = {**info, "rule_id": MUSIC_HEADSET_RULES[card], "trigger": "headset", "need_headset": True}
            r.log(f"检测到{'蓝牙' if kind == 2 else '有线'}耳机，使用耳机规则 {info['rule_id']}")

    result = {
        "card": card,
        "label": info["label"],
        "rule_id": info["rule_id"],
        "wait_sec": wait_sec,
        "app": info["app"],
    }
    if card in RULE_CONTROLLED_CARDS:
        result["frequency"] = {"daily_limit": 2, "minimum_interval_seconds": 0 if card == "qqmusic" else 7200}

    if card == "qqmusic":
        _prepare(dev, r)
        try:
            r.step("先检查桌面已有的 QQ 音乐卡片")
            hit = _card_visible(dev, card, info, r)
            if hit:
                r.pre_hit = hit
                if not r.confirm():
                    raise UiError("已有 QQ 音乐卡片未确认，保留当前时间")
                return {**result, "ok": True, "existing_card": True,
                        "summary": "已识别桌面 QQ 音乐卡片，未调时或重复投递"}
        finally:
            dev.stayon(False)
    if card in PROD_CLOUD_CARDS:
        prepare_prod_cloud(dev, r)

    if card == "audiobook":
        _prepare(dev, r)
        r.step("先检查已有听书卡，避免调时间使已出卡过期")
        hit = _card_visible(dev, card, info, r)
        if hit is not None:
            r.pre_hit = hit
            if not r.confirm():
                raise UiError("已发现听书卡，但截图入库失败；保留当前时间")
            r.ok("已有听书卡，保留时间和原有频控，不重复触发")
            return {**result, "ok": True, "existing_card": True,
                    "summary": "已识别现有听书卡，未调时间或重复投递"}
    if card in COMMUTE_CARDS:
        import datetime as dt
        _prepare(dev, r)
        now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        if next_commute_time(now) == now:
            hit = _card_visible(dev, card, info, r)
            if hit is not None:
                r.pre_hit = hit
                if not r.confirm():
                    raise UiError("已发现目标通勤卡，但截图入库失败；保留当前时间")
                return {**result, "ok": True, "existing_card": True,
                        "summary": "已在工作日通勤窗口识别目标地图卡，未调时间或重投"}

    app = _ensure_installed(dev, r, info, pkg or None)
    result["app"] = app
    result["app_installed"] = True
    info = {**info, "app": app, "preserve_frequency": card in RULE_CONTROLLED_CARDS,
            "stop_playback": _stop_playback_choice(card, stop_playback)}

    if info["preserve_frequency"]:
        result["mock_country"] = False
        r.log("保留原子服务及原有频控，国家条件交由本轮规则判定，不自动重启 brain")
    else:
        result["mock_country"] = ensure_country_cn(dev, r)

    if card == "audiobook" or card in MEDIA_CARDS:
        import datetime as dt
        now = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
        target = ensure_rule_window(dev, info) if info.get("window") else now
        day, hh, mm = target.date(), target.hour, target.minute
        r.log("保留当前时间或进入下一个有效窗口；仅明确频控拦截时顺延")
    else:
        day, hh, mm = _target_time(info, hour, minute, dev, r)
        set_system_datetime(dev, r, day, hh, mm)
    result["time"] = f"{day} {hh:02d}:{mm:02d}"

    r.step("回桌面并保持亮屏")
    _prepare(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.6)
    dev.stayon(True)

    hit = None
    found_before_rule_match = False
    try:
        # 一条规则可能有多个能力同时不过，补救完要重发事件再看。
        # 满额日和听书冷却不消耗其它能力的补救次数。
        last_interval_clock = None
        rnd = remedies = 0
        last_full_day = None
        while True:
            r.check()
            rnd += 1
            if (card in ("audiobook", "qqmusic") or card in COMMUTE_CARDS) and rnd > 1:
                hit = _card_visible(dev, card, info, r)
                if hit is not None:
                    probe["matched"] = True
                    found_before_rule_match = True
                    result["existing_card"] = True
                    break
            r.step(f"发送 {_TRIGGER_LABEL[info.get('trigger', 'app')]}"
                   f"（规则 {info['rule_id']}）")
            probe = _fire_probe(dev, app, info["rule_id"],
                                trigger=info.get("trigger", "app"))
            result["country"] = probe["country"]
            result["usage_ms"] = probe["usage"]
            if card == "music" and info.get("need_headset"):
                result["matched_app"] = probe.get("usage_app")
                if pkg:
                    _require_selected_music_app(app, probe)
            result["rule_matched"] = probe["matched"]
            result["tries"] = rnd
            if probe["matched"]:
                r.ok(f"规则 {info['rule_id']} 整条通过")
                break

            r.log(_brief_blocked(info, probe["blocked"], probe))
            if card in RULE_CONTROLLED_CARDS or probe["blocked"] == "22":
                import datetime as dt
                current = dt.datetime.strptime(fast_clock.read_clock_text(dev), "%Y-%m-%d %H:%M:%S")
                day, hh, mm = current.date(), current.hour, current.minute
            if card in RULE_CONTROLLED_CARDS:
                result["frequency"].update(interval_seconds=probe.get("min_interval_need"),
                                           day_counts=probe.get("day_counts", []))
                # 出卡与规则日志异步：日志可能已经是下一轮的频控拒绝。
                # 每次补救前重新看桌面，有卡立即结束，不再跳时或重发。
                hit = _card_visible(dev, card, info, r) if card not in MEDIA_CARDS or card == "qqmusic" else None
                if card == "qqmusic" and not hit and probe["blocked"] in ("21", "22"):
                    hit = _recover_qqmusic(dev, r, before_clock_change=True)
                    # 无卡时仍须通过下方本轮计数或最小间隔校验，才允许调时。
                if hit is not None:
                    probe["matched"] = True
                    found_before_rule_match = True
                    result["existing_card"] = True
                    break
            if probe["blocked"] == "22" and not any(
                    int(limit) > 0 and int(count) >= int(limit)
                    for limit, count in probe.get("day_counts", [])):
                raise UiError("规则报告能力 22 拦截，但缺少本轮满额计数证据；保留时间，不盲目换日")
            if probe["blocked"] == "22":
                if last_full_day is not None and day <= last_full_day:
                    raise UiError("设备日期未向前推进，停止重复投递")
                last_full_day = day
            elif card == "audiobook" and probe["blocked"] == "21":
                if last_interval_clock is not None and current <= last_interval_clock:
                    raise UiError("设备时间未向前推进，停止重复投递")
                last_interval_clock = current
            else:
                if remedies >= 4:
                    break
                remedies += 1
            day, did = _handle_blocker(dev, r, info, probe, day, hh, mm, accum_min)
            if not did:
                break

        # 能力 21 会把时钟拨到别的日子，hh/mm 这时已经不代表设备上的时间了。
        clock = fast_clock.read_clock_text(dev)
        result["time"] = clock or f"{day} {hh:02d}:{mm:02d}"

        if not probe["matched"]:
            now = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
            raise UiError(
                f"{info['label']} 没出卡。\n"
                f"{_brief_blocked(info, probe['blocked'], probe)}\n"
                f"已用包名：{app}；规则：{info['rule_id']}；设备时间：{now}"
            )

        r.step(f"回桌面智慧建议小部件实时检查（{wait_sec} 秒）")
        if card == "video":
            hit, result["video_template_recovered"] = _watch_video_card(dev, r, info, wait_sec)
            if result["video_template_recovered"]:
                result["tries"] += 1
                result["time"] = fast_clock.read_clock_text(dev) or result["time"]
        else:
            hit = hit or _watch_card(dev, r, card, info, wait_sec)
        if hit is None and card == "qqmusic":
            hit = _recover_qqmusic(dev, r)
        if hit is None and card == "audiobook":
            raise UiError("听书规则已通过但暂未识别到卡面；保留时间、缓存和频控，不重启桌面或重复投递")
        if hit is None and card in COMMUTE_CARDS:
            raise UiError("通勤规则已通过但尚未确认目标地图卡；保留时间、缓存和频控，不把其它地图卡判作成功")
        if hit is None and card in MEDIA_CARDS:
            raise UiError("规则已通过但尚未识别到目标媒体卡；保留时间、缓存和频控，不重复投递")
        if hit is not None:
            r.pre_hit = hit
            r.shot(info["label"])
            r.log(f"实时认到卡片「{hit.text}」，交给自动识别入库")

        # 无论有没有 pre_hit 都要走一次 r.confirm()：
        # 它会短路用 pre_hit 那张卡入库（截图 → 抠成透明圆角 → 存卡片库），
        # 也会把 confirmed_ok 写进 _confirm_state。少了这一步卡片库是空的。
        r.step("确认卡片是否出现")
        if not r.confirm():
            dev.shell("cmd statusbar expand-notifications")
            time.sleep(1.0)
            r.shot("通知栏")
            ok = r.confirm()
            dev.shell("cmd statusbar collapse")
            if not ok:
                raise UiError("规则已经通过，但桌面和通知栏都没确认到卡片。")
        ensure_home_before_confirm(dev, r)

        # 点卡落点校验放在入库之后：入库要的是「卡片出现那一刻」的桌面截图，
        # 先点卡会把手机带到 App 里、卡片也可能被消费掉，再截图就什么都拍不到。
        # 落点不对时照样抛错让整轮判失败，只是卡片图已经入库（卡片本身没问题，
        # 有问题的是它点开跳去的应用）。
        if card in CLICK_TARGET_CARDS and not (card == "qqmusic" and found_before_rule_match):
            result["click_target"] = _verify_click_target(dev, r, hit, info, card)

        result["ok"] = True
        result["summary"] = (
            f"已确认桌面{info['label']}，未重复投递规则。"
            if found_before_rule_match else
            f"完成。规则 {info['rule_id']} 已通过，桌面智慧建议小部件应出现{info['label']}。"
        )
    finally:
        dev.stayon(False)

    result["device_time_after"] = dev.shell(
        "date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="生活卡片场景（导航/听歌/视频/音乐/听书）")
    ap.add_argument("--card", default="navi", choices=sorted(CARDS))
    ap.add_argument("--serial", default=None, help="设备序列号（接了多台时必须指定）")
    ap.add_argument("--hour", type=int, default=None)
    ap.add_argument("--minute", type=int, default=None)
    ap.add_argument("--wait-sec", type=int, default=CHECK_WINDOW_SEC)
    ap.add_argument("--accum-min", type=int, default=0)
    ap.add_argument("--pkg", default=None,
                    help="显式指定用哪个已装 App 触发（不给就按 prefer 自动挑）")
    args = ap.parse_args()
    try:
        out = run(emit=_cli_emit, dev=Device(serial=args.serial) if args.serial else None,
                  card=args.card, hour=args.hour,
                  minute=args.minute, wait_sec=args.wait_sec,
                  accum_min=args.accum_min, pkg=args.pkg)
    except UiError as exc:
        print(f"\n失败：{exc}")
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
