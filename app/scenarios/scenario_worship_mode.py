"""开启礼拜模式卡片（规则 10098 / 孟加拉 BD / 宣礼前提醒）。

真实规则（反编译 `assets/rule/AITIPS_WORSHIP_MODE.json`，rule_id=10098）：
  intent_id = transsion.intent.aitips.AITIPS_Worship_Mode
  abilities = [2, 15, 21, 29, 43, 59]，logic_type = AND
    * ability 59 `WorshipModeAbility`  EQUAL Int ["0"]
      → 系统设置 / 声音与振动 / 礼拜模式 必须是**关闭**状态
    * ability 2  TimeAbility            RANGE ["10_00_00","23_59_59"] type=DAY
      → 只在 10:00~23:59 出卡
    * ability 29 CountryAreaAbility     CONTAIN ["BD"]
      → OOBE 国家必须是孟加拉
    * ability 15 MaxCountAbility        EQUAL Int ["3"]   → 总共 3 次
    * ability 43 MonthMaxCountAbility   EQUAL Int ["2"]   → 30 天内 2 次
    * ability 21 MinTimeIntervalAbility SMALLER Int ["7"] type=DAY
      → 距上次展示至少 7 天

前置条件（真机验证，见 README）：
  1. `persist.tr_oobe.country` = BD（OOBE 选了孟加拉，否则规则 29 直接不评）。
  2. 设置 / 声音与振动 / 礼拜模式 = 关闭（ability 59 读这个开关）。
  3. 时钟 App 里「穆斯林时钟」总开关打开，且**已授予定位权限**
     （`pm grant com.transsion.deskclock android.permission.ACCESS_FINE_LOCATION`）。
     没定位权限时城市显示「未知城市」、礼拜时间全是 `--:--`，
     logcat 会打 `addMuslimsAlarms fail calendars null`，卡片永远不出。
  4. 把系统时间拨到某个礼拜前 15~30 分钟，熄屏→亮屏→解锁就出卡。

为什么礼拜时间要读 logcat 而不是算：
  礼拜时间由时钟 App 用定位 + 计算方法（埃及综合调查局 / 哈乃斐学派等）
  现场算，不同城市、不同教法学派结果都不同，我们复算会和 App 不一致。
  时钟 App 每次进穆斯林时钟页都会打印
    `MuslimAlarmFragment: alarmTime: HH:MM`（晨礼/日出/晌礼/晡礼/昏礼/宵礼）
  这里直接抓这几行，取「下一个还没到的礼拜」往前推 PRE_MIN。

频控说明：ability 15=3 / 43=2 / 21=7 天的计数在 atomicbrain 的持久存储里，
`pm clear com.transsion.atomicbrain` 能清（但用户要求「只有恢复出厂才能重置」，
所以本场景默认**不**清频控；只有显式传 reset_freq=True 才清）。

2026-11-19 前端三项优化：
  1. trigger_no「第几次触发」：ability 21（间隔 7 天）和 43（30 天 2 次）都是按
     「上次展示」算的，同一天重复触发必被拦。前端选「第 2 次」自动顺延 8 天、
     「第 3 次」顺延 38 天；选「自动」时按 今天 → +8 → +38 依次试，被频控拦下
     就自动往后顺延（拦的是 59/29/2 就不顺延，那属于前置条件没满足）。
  2. prayer「礼拜时段」：可选 晨礼/晌礼/晡礼/昏礼/宵礼，选中就把系统时间拨到
     该礼拜前 lead_min 分钟（15~30）。auto = 取最早落在 10:00~23:59 出卡窗口的
     那个礼拜。礼拜名-时刻表直接从时钟主页控件树读（clockname_N / time_N 成对
     出现，N=1..6 依次是 晨礼/日出/响礼/晡礼/昏礼/宵礼），语言无关。
  3. 缩短流程：时钟 App **只启动一次**，同一次 logcat + 控件树同时给出「礼拜
     时间表」和「穆斯林时钟是否已开」，已开就完全跳过设置页（旧流程要 force-stop
     + 两次 dump + 点两下 ≈ 20 秒）；礼拜模式开关改走设置 App 导出的专用
     Activity `com.android.settings.PRAYER_MODE`（2.5 秒到位），旧的「声音与
     振动页逐行试」只作兜底。
"""
from __future__ import annotations

import datetime as _dt
import re
import time

import app.cards.card_probe as card_probe
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import (
    KEY_BACK,
    KEY_HOME,
    KEY_POWER,
    KEY_WAKEUP,
    Device,
    UiError,
)

from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    disconnect_network,
    ensure_home_before_confirm,
    restore_network,
    set_system_datetime,
)

# ── 常量 ────────────────────────────────────────────────────────────────
RULE_ID = "10098"
INTENT = "transsion.intent.aitips.AITIPS_Worship_Mode"
ATHENA = "Aitips_AITIPS_Worship_Mode"

COUNTRY_PROP = "persist.tr_oobe.country"
COUNTRY_WANT = "BD"

DESKCLOCK_PKG = "com.transsion.deskclock"
TACS_PKG = "com.transsion.atomiccore"
DEF_CHECK_URI = ("content://com.transsion.tcs.channel.provider"
                "/atomicCheckIntentId/")
PERM_FINE = "android.permission.ACCESS_FINE_LOCATION"
PERM_COARSE = "android.permission.ACCESS_COARSE_LOCATION"

# 设置里「礼拜模式」入口
SOUND_SETTINGS_ACTION = "android.settings.SOUND_SETTINGS"

# 出卡时间窗（规则 ability 2）
WINDOW_HOUR_MIN = 10
WINDOW_HOUR_MAX = 23

# 卡片文案关键词（三语都认，但真机控件树里是系统语言渲染的文字）
# 三语真实文案直接取自卡片模板 TPK 的 i18n（权威来源，不用猜）：
#   i18n/zh.json    : worship_card_title=启用礼拜模式 / worship_card_button=立即启用
#   i18n/en-US.json : worship_card_title=Turn On Prayer Mode / worship_card_button=Turn On
#   i18n/ar.json    : worship_card_title=تشغيل وضع الصلاة  / worship_card_button=تشغيل
# TPK 解包位置：atomiccore.apk 内 assets/prebuild_tpk/
#   com.transsion.atomicbrain.aitips.worship_mode.tpk
CARD_KEYWORDS = ("启用礼拜模式", "立即启用",
                 "Turn On Prayer Mode", "Turn On",
                 "تشغيل وضع الصلاة", "تشغيل",
                 "Enable worship mode", "Enable Worship Mode",
                 "تفعيل وضع العبادة", "وضع الصلاة",
                 "Worship mode", "worship mode")

# 时钟首页「更多选项」按钮的 content-desc（三语 + 常见变体）。
# 注意阿语实测是「خيارات أكثر」（أكثر 不是 أخرى），两种都留着。
MORE_DESC = ("更多选项", "More options", "More",
             "خيارات أكثر", "خيارات أخرى", "المزيد")

# 语言无关的兜底：时钟首页右上角那个按钮的 rid（RTL 下会自动镜像到左边）。
MORE_RID = "toolbar_right_icon_container"

# 礼拜前的提前量：用户口径「礼拜前 15~30 分钟」出卡，默认 18 分钟
LEAD_MIN = 18
LEAD_MIN_RANGE = (15, 30)

# 礼拜模式开关的专用 Activity（设置 App 导出，2026-11-19 用
# `dumpsys package com.android.settings | grep -i prayer` 挖出来的）：
#   action com.android.settings.PRAYER_MODE
#   → com.android.settings/.Settings$PrayerModeActivity
# 比「声音与振动页逐行点进去试」快 10 秒以上，且不用猜页面结构。
PRAYER_MODE_ACTION = "com.android.settings.PRAYER_MODE"

# 时钟主页「穆斯林」标签的六个时刻：控件树里 clockname_N 与 time_N 成对出现，
# N=1..6 **固定**是下面这个顺序（2026-11-19 X6765 实测，语言切换后顺序不变，
# 只换文字）。第 2 项是日出，不是礼拜，但占着下标，所以整表照抄。
# 元组：(N, 内部 key, 中文名, 英文/其它语种别名, 阿语别名)
PRAYER_SLOTS = (
    (1, "fajr", "晨礼", ("Fajr", "Fajr prayer", "الفجر")),
    (2, "sunrise", "日出", ("Sunrise", "الشروق")),
    (3, "dhuhr", "晌礼", ("Dhuhr", "Zuhr", "Duhr", "الظهر")),
    (4, "asr", "晡礼", ("Asr", "العصر")),
    (5, "maghrib", "昏礼", ("Maghrib", "المغرب")),
    (6, "isha", "宵礼", ("Isha", "العشاء")),
)
# 中文名在真机上有两套写法（「响礼」/「晌礼」、「晡礼」/「脯礼」），都收。
PRAYER_CN_ALIAS = {
    "晌礼": ("晌礼", "响礼"),
    "晡礼": ("晡礼", "脯礼", "哺礼"),
}
# 前端「礼拜时段」下拉可选项（不含日出——它不属于五次礼拜）
PRAYER_KEYS = ("auto", "fajr", "dhuhr", "asr", "maghrib", "isha")
PRAYER_SEQ = ("fajr", "dhuhr", "asr", "maghrib", "isha")
PRAYER_CN = {key: cn for _i, key, cn, _a in PRAYER_SLOTS}
PRAYER_LABEL = {
    "auto": "自动（取当天最早可用的一次礼拜）",
    "fajr": "晨礼",
    "dhuhr": "晌礼",
    "asr": "晡礼",
    "maghrib": "昏礼",
    "isha": "宵礼",
}

# 规则 10098 的 ability 判定顺序（AND 短路：sb 里是「已通过」的 ability，
# 第一个不在 sb 里的就是被拦下的那一个）。日志原文：
#   I/TAB.RuleManager: isRuleMatch AND not match:sb=2,29,15,43,21, ruleId=10098
ABILITY_ORDER = ("2", "15", "21", "29", "43", "59")
ABILITY_NAMES = {
    "2": "时间窗不在 10:00~23:59",
    "15": "总共 3 次的额度已用满",
    "21": "距上次展示不足 7 天",
    "29": "OOBE 国家不是孟加拉（BD）",
    "43": "30 天内 2 次的额度已用满",
    "59": "礼拜模式还开着（ability 59 要求关闭）",
}

# 「第几次触发」→ 日期顺延天数。
# 频控（ability 21 间隔 7 天 / 43 三十天 2 次）都是按「上次展示」算的，
# 所以第 2 次必须顺延 ≥8 天、第 3 次要等首秀满 30 天（≈38 天）。
TRIGGER_NO_SHIFT = {1: 0, 2: 8, 3: 38}
# auto：从当天开始试，被频控拦下再逐级顺延
AUTO_SHIFTS = (0, 8, 38)
# 这些 ability 失败才值得「顺延日期重试」：
#   21 = MinTimeIntervalAbility（距上次展示不足 7 天）
#   43 = MonthMaxCountAbility（30 天 2 次用满，顺延到 30 天后可能过）
# 15（总共 3 次用满）顺延也没用，直接报错让用户知道。
RETRY_BLOCK_ABILITIES = ("21", "43")

# 智慧建议卡片区（1080x2364 基准）
CARD_BOX = (546, 189, 1032, 717)
WIDGET_BOX = CARD_BOX

OFF_SEC = 6
WAIT_CARD_SEC = 10
UNLOCK_SWIPE = (540, 2100, 540, 800, 260)


# 时钟 App 首页「更多选项」按钮与「穆斯林时钟」菜单项的坐标
# （1080x2364 基准，真机实测；不同分辨率按比例缩放）。
# 为什么需要坐标兜底：时钟设置页里有持续动画，`uiautomator dump` 经常拿不到
# idle state，8 次重试要烧掉 120 秒以上，而这两个点击位置是固定的。
CLOCK_MORE_PT = (966, 194)
CLOCK_MUSLIM_PT = (792, 224)
BASE_W, BASE_H = 1080, 2364


def _pt(dev: Device, pt: tuple[int, int]) -> tuple[int, int]:
    """把 1080x2364 基准坐标按实际屏幕缩放。"""
    try:
        w, h = dev.screen_size()
    except Exception:            # noqa: BLE001
        return pt
    return (int(pt[0] * w / BASE_W), int(pt[1] * h / BASE_H))


def _is_rtl(dev: Device) -> bool:
    """当前系统语言是不是从右往左（阿语/希伯来/波斯/乌尔都）。

    RTL 下工具栏右上角的按钮会镜像到左上角，固定坐标兜底必须跟着翻。
    """
    try:
        loc = (dev.shell("getprop persist.sys.locale")
               or dev.shell("getprop ro.product.locale") or "").strip()
    except Exception:            # noqa: BLE001
        return False
    return loc.split("-")[0].lower() in ("ar", "he", "iw", "fa", "ur")


def _pt_rtl(dev: Device, pt: tuple[int, int]) -> tuple[int, int]:
    """按语言方向镜像横坐标后再缩放（RTL 下 x → 屏宽 - x）。"""
    x, y = _pt(dev, pt)
    if _is_rtl(dev):
        try:
            w = dev.screen_size()[0]
        except Exception:        # noqa: BLE001
            return (x, y)
        return (w - x, y)
    return (x, y)


# ── 通用小工具 ──────────────────────────────────────────────────────────
def _dump_retry(dev: Device, tries: int = 2):
    """读控件树，失败就快速放弃（**不要多试**）。

    2026-11-30 实测（LK7k / Android 17，见 README「dump 有毒」）：
      · 这台机器上 uiautomator 一旦坏掉就是持续坏掉，单次白等 4~6 秒；
      · 连续 3~4 次 dump 会把 adbd 打崩、整机从 adb 掉线（复现 2 次）。
    旧实现的默认次数是 8，且 per-try 还 pkill + sleep 0.8 —— 一次识别能
    刷出十几行 `落盘式 dump 没拿到完整控件树` 并耗掉 100+ 秒，正是用户
    反馈的「每次运行一直在识别」。

    现在默认只试 2 次；Device.dump() 自己带熔断，失败后再调会立刻抛
    UiError，这里的循环自然一瞬间走完。调用方必须把 `[]` 当成
    「这台机器读不到控件树」，立刻走 logcat / 固定坐标的兜底路径。
    """
    for _ in range(tries):
        try:
            ns = dev.dump()
            if ns:
                return ns
        except Exception:
            pass
        try:
            dev.shell("pkill -9 -f uiautomator")
        except Exception:
            pass
    return []


def _by_rid(ns, suffix):
    return next((n for n in ns if (n.rid or "").endswith(suffix)), None)


def _country(dev: Device) -> str:
    return (dev.shell(f"getprop {COUNTRY_PROP}") or "").strip().upper()


def _check_country(dev: Device, r: Runner) -> str:
    """规则 ability 29 CONTAIN ["BD"]：OOBE 国家必须是孟加拉。"""
    r.step(f"检查 OOBE 国家是否为孟加拉（{COUNTRY_WANT}）")
    value = _country(dev)
    if value != COUNTRY_WANT:
        raise UiError(
            f"OOBE 国家不是孟加拉：{COUNTRY_PROP}={value!r}，规则 {RULE_ID} 的 "
            f"ability 29 要求国家含 {COUNTRY_WANT!r}，当前设备不会出卡。"
            "请先在手机里恢复出厂并从 OOBE 选孟加拉（或 adb setprop "
            f"{COUNTRY_PROP} {COUNTRY_WANT} 后再试）。")
    r.ok(f"{COUNTRY_PROP} = {value}")
    return value


# ── 权限 / 开关 ─────────────────────────────────────────────────────────
def _permission_granted(dev: Device, perm: str) -> bool:
    out = dev.shell(
        f"dumpsys package {DESKCLOCK_PKG} | grep -E '{perm.split('.')[-1]}: granted' | head -1")
    return "granted=true" in (out or "")


def _ensure_location_permission(dev: Device, r: Runner) -> None:
    """时钟 App 缺定位权限 → 城市「未知城市」→ 礼拜时间全 --:-- → 永不出卡。

    `pm grant` 不需要 root（实测 uid=2000 shell 就能授），比走 UI 弹窗稳得多。
    """
    r.step("授予时钟 App 定位权限")
    need = [p for p in (PERM_FINE, PERM_COARSE) if not _permission_granted(dev, p)]
    if need:
        dev.shell("; ".join(f"pm grant {DESKCLOCK_PKG} {p}" for p in need))
        time.sleep(0.8)
    missing = [p for p in (PERM_FINE, PERM_COARSE) if not _permission_granted(dev, p)]
    if missing:
        r.log(f"定位权限仍缺失：{missing}，卡片可能因为「未知城市」不出，继续尝试")
        return False
    r.ok("ACCESS_FINE_LOCATION / ACCESS_COARSE_LOCATION 均已授予")
    # 不在这里重启时钟：下一步 _read_clock_home 会 force-stop 后显式启动一次，
    # 同一次启动就足够让时钟重新拉城市与礼拜时间（省一次 3 秒的 monkey 启动，
    # 也避开 monkey 恢复上次 Activity 的坑）。
    return bool(need)


def _switches(ns) -> list:
    """取控件树里所有 switchWidget，按 y 排序（主开关在最上面）。"""
    out = [n for n in ns if (n.short_id or "") == "switchWidget"]
    out.sort(key=lambda n: n.bounds[1])
    return out


def _sound_rows(dev: Device) -> list:
    """声音与振动页里可点击的条目行（`android:id/title`，按 y 排序）。"""
    rows = [n for n in _dump_retry(dev)
            if (n.short_id or "") == "title" and n.bounds[1] > 400
            and 20 < (n.bounds[3] - n.bounds[1]) < 90]
    rows.sort(key=lambda n: n.bounds[1])
    return rows


def _open_worship_mode_page(dev: Device, r: Runner):
    """兜底路径：进 设置 / 声音与振动 / 礼拜模式 详情页。

    只在专用 Activity（`_open_prayer_mode_page` 的快路径）打不开时才会用到，
    所以这里不再追求速度，只要能命中就行。

    这个开关不在 settings 数据库里（`settings list global|secure|system`
    grep worship/muslim 全空；toggle 前后 diff 只有 `global:zen_mode 0→1`），
    只能读 UI。

    **语言无关定位**：礼拜模式在声音与振动页里不是第一个 title 行（第一个通常是
    勿扰模式），但它的详情页有 **≥6 个 switchWidget**（1 个主开关 + 6 个礼拜），
    这是与语言无关的结构特征。所以按 title 行 y 坐标逐个试，命中就停。
    """
    dev.shell(f"am start -a {SOUND_SETTINGS_ACTION}")
    time.sleep(2.5)
    rows = _sound_rows(dev)
    for idx, row in enumerate(rows[:6]):
        dev.tap_node(row)
        time.sleep(2.0)
        switches = _switches(_dump_retry(dev, tries=3))
        if len(switches) >= 6:
            r.log(f"礼拜模式详情页命中（声音与振动页第 {idx + 1} 个条目，"
                  f"{len(switches)} 个开关）")
            return True, switches
        dev.key(KEY_BACK)
        time.sleep(1.0)
        rows = _sound_rows(dev)
    dev.key(KEY_BACK)
    time.sleep(0.8)
    return False, []


def _open_prayer_mode_page(dev: Device, r: Runner) -> list:
    """打开「礼拜模式」详情页，返回页内 switchWidget 列表（按 y 排序，[0]=主开关）。

    快路径：设置 App 导出的专用 Activity —— action `com.android.settings.PRAYER_MODE`
    → `com.android.settings/.Settings$PrayerModeActivity`。2026-11-19 X6765 实测
    `am start` 后 2.5 秒 dump 就能拿到完整 80 个节点（主开关在 y≈459、
    6 个礼拜行在 y≥839），比原来「声音与振动页挨行点进去试」快 10 秒以上，
    也不用猜页面结构。

    注意：`am start -W` 版本在页面还没渲染完时就返回，dump 只有 2 个节点，
    所以这里不用 -W，统一依赖 `_dump_retry` 的多次重试。
    """
    dev.shell(f"am start -a {PRAYER_MODE_ACTION}")
    time.sleep(2.5)
    switches = _switches(_dump_retry(dev, tries=4))
    if len(switches) >= 6:
        return switches
    r.log("专用 Activity 没拿到礼拜模式页，回退「声音与振动」逐行查找")
    ok, switches = _open_worship_mode_page(dev, r)
    return switches if ok else []


def _close_page(dev: Device) -> None:
    """从详情页退回桌面（BACK 一次 + HOME，比连按 BACK 稳）。"""
    dev.key(KEY_BACK)
    time.sleep(0.6)
    dev.key(KEY_HOME)
    time.sleep(0.6)


def _zen_mode(dev: Device) -> int | None:
    """读系统 zen_mode（settings get global zen_mode，约 0.07s）。

    **为什么能用**：见 _open_worship_mode_page 的注释 —— 礼拜模式开关不在
    settings 库里，toggle 前后全库 diff 只有 global:zen_mode 0→1 一项。
    也就是说「礼拜模式开 ⇒ zen_mode=1」，反过来 **zen_mode=0 就能反证礼拜模式
    是关的**，一次 0.07s 的查询顶替「am start + 两次 dump」的十几秒。

    **只用于证否**：zen_mode=1 不能正证（别的勿扰也会是 1），那一侧老老实实读 UI。
    """
    try:
        out = (dev.shell("settings get global zen_mode") or "").strip()
    except Exception:
        return None
    return int(out) if out.lstrip("-").isdigit() else None


def _worship_mode_on(dev: Device, r: Runner) -> bool | None:
    """读「礼拜模式」开关状态；读不到返回 None。"""
    r.step("读取「礼拜模式」开关状态（设置 · 礼拜模式）")
    zen = _zen_mode(dev)
    if zen == 0:
        r.ok("礼拜模式已关闭（zen_mode=0 快判，不进设置页）")
        return False
    switches = _open_prayer_mode_page(dev, r)
    if not switches:
        r.log("读不到礼拜模式开关状态（详情页没找到 6 个以上 switchWidget）")
        return None
    state = (switches[0].attrs.get("checked") or "").lower() == "true"
    _close_page(dev)
    r.ok(f"礼拜模式当前：{'已开启' if state else '已关闭'}")
    return state


def _ensure_worship_mode_off(dev: Device, r: Runner) -> None:
    """规则 ability 59 = EQUAL ["0"] → 礼拜模式必须关闭。"""
    state = _worship_mode_on(dev, r)
    if state is None:
        r.log("无法确认真实开关状态，按「已关闭」继续（设备当前实测为关闭）")
        return
    if state is False:
        r.ok("礼拜模式已关闭，满足 ability 59 = 0")
        return

    r.step("关闭礼拜模式")
    switches = _open_prayer_mode_page(dev, r)
    if not switches:
        raise UiError("找不到礼拜模式详情页，无法关闭礼拜模式")
    if (switches[0].attrs.get("checked") or "").lower() == "true":
        dev.tap_node(switches[0])
        time.sleep(1.8)
        now_switches = _switches(_dump_retry(dev, tries=3))
        if now_switches and (now_switches[0].attrs.get("checked") or "").lower() == "true":
            raise UiError("点了主开关，礼拜模式仍是开启状态")
    _close_page(dev)
    r.ok("礼拜模式已关闭")


def _open_muslim_clock_page(dev: Device, r: Runner) -> bool:
    """进 时钟 / 更多 / 穆斯林时钟 设置页。返回是否成功。

    定位顺序（越靠前越稳）：
    1. 时钟首页「更多选项」按钮：控件树按 `MORE_DESC` 三语文案找 → 按
       rid `toolbar_right_icon_container` 找（**RTL 下这个按钮镜像到左边，
       但 rid 不变，所以这一条是真正的语言/方向无关兜底**）。
    2. 两者都没命中才用固定坐标 —— 时钟设置页有持续动画，uiautomator 经常
       拿不到 idle state，纯靠 dump 会白等两分钟（实测 8 次重试 = 128 秒）。
       坐标按 LTR 给，`_pt_rtl` 会按方向镜像。
    """
    dev.shell(f"am force-stop {DESKCLOCK_PKG}")
    time.sleep(0.8)
    # 为什么不用 monkey：monkey 会恢复 App 上次停留的 Activity，如果上一次跑完
    # 停在 MuslimSettings 页，重启后仍回那里，而 alarmTime 只在时钟主页的
    # 「穆斯林」标签真正显示时才会打印（实测 monkey 路径 0 条日志）。
    # 显式走 LAUNCHER 入口才稳定回到 DeskClock 主页。
    dev.shell(f"am start -a android.intent.action.MAIN "
              f"-c android.intent.category.LAUNCHER -n {DESKCLOCK_PKG}/.DeskClock")
    time.sleep(3.5)

    ns = _dump_retry(dev, tries=3)
    more = next((n for n in ns
                 if any(d in ((n.desc or "") + (n.text or "")) for d in MORE_DESC)), None)
    if more is None:
        more = _by_rid(ns, MORE_RID)
    if more is not None:
        dev.tap_node(more)
    else:
        r.log("控件树里没找到「更多选项」，用固定坐标点（按语言方向镜像）")
        dev.tap(*_pt_rtl(dev, CLOCK_MORE_PT))
    time.sleep(1.5)

    item = _by_rid(_dump_retry(dev, tries=3), "btn_muslim_settings")
    if item is not None:
        dev.tap_node(item)
    else:
        r.log("更多菜单里没找到「穆斯林时钟」，用固定坐标点（按语言方向镜像）")
        dev.tap(*_pt_rtl(dev, CLOCK_MUSLIM_PT))
    time.sleep(3.0)
    return True


def _muslim_clock_on(dev: Device, r: Runner) -> bool | None:
    """进 时钟 / 更多 / 穆斯林时钟 读总开关。读不到返回 None。"""
    r.step("读取「穆斯林时钟」总开关（时钟 App）")
    _open_muslim_clock_page(dev, r)
    ns = _dump_retry(dev, tries=3)
    state: bool | None = None
    for n in ns:
        if (n.cls or "").endswith("Switch") and (n.short_id or "") == "":
            state = (n.attrs.get("checked") or "").lower() == "true"
            break
    if state is True:
        r.ok("穆斯林时钟已开启")
    elif state is False:
        r.ok("穆斯林时钟当前是关闭的")
    else:
        r.log("穆斯林时钟页没有找到总开关（无 rid 的 Switch）")
    return state


def _muslim_clock_signal_text(out: str) -> bool | None:
    """从一段 logcat 文本里判总开关状态（纯函数，省一次 logcat）。"""
    if "MuslimAlarmFragment: alarmTime" in out or "checkMuslimClock:state=1" in out:
        return True
    if "MuslimAlarmFragment" in out or "DeskClockApplication" in out:
        return False
    return None


def _muslim_clock_signal(dev: Device) -> bool | None:
    """从 logcat 判「穆斯林时钟总开关」是开还是关（不进设置页）。

    2026-11-19 X6765 对照实验（把开关关掉再重启时钟，见 _worship_logs/p6_probe.txt）：
      · **已开启**：时钟主页一启动就打 6 条 MuslimAlarmFragment: alarmTime: HH:MM
        + TAB.ClockDataProvider: checkMuslimClock:state=1
      · **已关闭**：整段 logcat 只有一条 DeskClockApplication: refreshLandStatus
        ... sIsAtomicLandMuslimAlarmEnable: true，**没有 alarmTime、没有
        checkMuslimClock** —— 注意这一行恒为 true，不能拿来当判定依据。
    返回 True / False；两条信号都没有（时钟没启动过）时返回 None，交回慢路径。
    """
    try:
        out = dev.shell("logcat -d -b all") or ""
    except Exception:                 # noqa: BLE001
        return None
    return _muslim_clock_signal_text(out)


def _ensure_muslim_clock_on(dev: Device, r: Runner,
                            state: bool | None = None) -> bool:
    """确保穆斯林时钟总开关是开的。

    state 由 _read_clock_home 在「重启时钟拿礼拜时间」的同一次启动里顺手带回
    （_muslim_clock_signal）——**已开启就直接返回，不再进
    时钟/更多/穆斯林时钟 设置页**。老版本每次都 force-stop 重启时钟 + 两次
    dump + 两下点击（约 20 秒，且实测有四成概率 dump 拿不到 idle 白等），
    这一条就是 2026-11-19 用户要的「已开就别再点进闹钟设置看」。
    判定为关、或判不出来时才走慢路径去设置页读/点 UI。
    """
    if state is None:
        state = _muslim_clock_signal(dev)
    if state is True:
        r.ok("穆斯林时钟已开启（时钟启动日志已打出礼拜时间，跳过设置页检查）")
        return True

    # 慢路径：进设置页读真实开关
    real = _muslim_clock_on(dev, r)
    if real is True:
        r.log("按设置页实际状态为准：穆斯林时钟已开启")
        return True
    if real is None:
        r.log("无法确认穆斯林时钟开关，按已开启继续")
        return True
    r.step("打开穆斯林时钟")
    # 已经停在穆斯林时钟页（上一步读状态时点进来了）
    sw = next((n for n in _dump_retry(dev, tries=3)
               if (n.cls or "").endswith("Switch") and (n.short_id or "") == ""), None)
    if sw is None:
        raise UiError("穆斯林时钟页找不到总开关")
    dev.tap_node(sw)
    time.sleep(2.0)
    sw2 = next((n for n in _dump_retry(dev, tries=3)
                if (n.cls or "").endswith("Switch") and (n.short_id or "") == ""), None)
    if sw2 is not None and (sw2.attrs.get("checked") or "").lower() != "true":
        raise UiError("点了穆斯林时钟总开关，但它仍是关闭状态")
    r.ok("穆斯林时钟已打开")


# ── 礼拜时间 ────────────────────────────────────────────────────────────
_TIME_RE = re.compile(r"alarmTime:\s*(\d{1,2}):(\d{2})")
_CLOCKNAME_RE = re.compile(r"clockname_(\d+)")
_TIME_RID_RE = re.compile(r"time_(\d+)$")

# 时钟主页的 tab 顺序（底部 dock 栏从左到右），首页默认落在「闹钟」tab
CLOCK_TAB_ALARM_PT = (145, 2233)
CLOCK_TAB_MUSLIM_PT = (312, 2233)
CLOCK_TAB_TEXT = {
    "alarm": ("闹钟", "Alarm", "المنبه", "منبه"),
    "muslim": ("穆斯林", "Muslim", "Muslims", "المسلمين", "مسلم"),
}


def _clock_pairs_from_nodes(ns) -> dict[str, tuple[int, int]]:
    """从时钟主页控件树里取「礼拜名 → 时刻」。

    时钟主页穆斯林标签里 clockname_N 与 time_N 成对出现，N=1..6 **固定**是
    晨礼/日出/响礼/晡礼/昏礼/宵礼（2026-11-19 X6765 实测，换语言只换文字、
    顺序不变）。同时命中中文名与英文/阿语别名，命中不了再退回下标。

    返回 {"fajr": (5, 58), "dhuhr": (12, 39), ...}；没解析出任何一对时返回 {}。
    """
    times: dict[int, tuple[int, int]] = {}
    names: dict[int, str] = {}
    for n in ns:
        rid = n.rid or ""
        m = _TIME_RID_RE.search(rid)
        if m:
            raw = (n.text or "").strip()
            tm = re.fullmatch(r"(\d{1,2}):(\d{2})", raw)
            if tm and 0 <= int(tm.group(1)) <= 23 and 0 <= int(tm.group(2)) <= 59:
                times[int(m.group(1))] = (int(tm.group(1)), int(tm.group(2)))
            continue
        m = _CLOCKNAME_RE.search(rid)
        if m:
            names[int(m.group(1))] = (n.text or "").strip()

    out: dict[str, tuple[int, int]] = {}
    for idx, key, cn, aliases in PRAYER_SLOTS:
        if idx not in times:
            continue
        name = names.get(idx, "")
        want_cn = PRAYER_CN_ALIAS.get(cn, (cn,))
        if name and not (any(w in name for w in want_cn)
                         or any(a.lower() in name.lower() for a in aliases)):
            continue                    # 名字对不上说明这一次的页面结构变了
        out[key] = times[idx]

    # 名字全没解析出来（比如换了别的语言）时，退回下标对应：只要 1..6 全在
    # 就按固定顺序填，日出也留着（run() 里会跳过它，它不属于五次礼拜）。
    if not out and all(i in times for i, _k, _c, _a in PRAYER_SLOTS):
        for idx, key, _cn, _aliases in PRAYER_SLOTS:
            out[key] = times[idx]
    return out


def _read_clock_home(dev: Device, r: Runner):
    """重启一次时钟主页，同时拿「礼拜名 → 时刻」和「穆斯林时钟总开关」。

    一次启动就能拿到两样东西：
      * 控件树里的 clockname_N / time_N（带礼拜名，N=1..6 顺序语言无关）
      * logcat 里的 6 条 MuslimAlarmFragment: alarmTime: HH:MM 与
        TAB.ClockDataProvider: checkMuslimClock:state=1（= 总开关已开）
    2026-11-19 实测：把总开关关掉再重启，这两类信号一条都不打
    （_worship_logs/p6_probe.txt），所以「有没有 alarmTime」就是开关状态判据。
    老实现要分两次启动（先点进设置页读开关、再重启读时刻），合并后省掉进
    设置页的那 20 秒，也就是「已开就别再点进设置看」的落地方式。

    返回 (pairs, muslim_on)：pairs 是 {"fajr": (5, 58), ...}，
    muslim_on 是 True / False / None（判不出来）。

    ⚠ 2026-11-30 改：**logcat 是主路径，控件树只是补充**。
    以前是「dump 4 次 × 3 轮」去凑 5 个时刻，在 LK7k 上一次 dump 就要
    4~6 秒、还经常读不到，于是日志里刷满「落盘式 dump 没拿到完整控件树」，
    启动一次时钟要磨 100 秒以上。而 logcat 一次只要 **0.64 秒**，且
    6 条 alarmTime 与 clockname_1..6 严格同序（晨礼/日出/晌礼/晡礼/昏礼/宵礼），
    已经能给出全部礼拜时刻 + 总开关状态。所以：
      1. 启动时钟后先等 alarmTime 行出现（轮询 logcat，最多 ~8s，
         通常 2~3 秒就有），拿到就**完全不需要 dump**；
      2. 只有 logcat 一直不出行时才补一次控件树（带礼拜名的时刻表）；
      3. 两边都拿不到才重启时钟再来一轮（最多 2 轮）。
    """
    r.step("启动时钟主页，读取礼拜时间与穆斯林时钟开关")
    pairs: dict[str, tuple[int, int]] = {}
    signal: bool | None = None
    for attempt in range(2):
        dev.shell("logcat -c")
        time.sleep(0.4)
        dev.shell(f"am force-stop {DESKCLOCK_PKG}")
        time.sleep(0.8)
        dev.shell(f"am start -a android.intent.action.MAIN "
                  f"-c android.intent.category.LAUNCHER -n {DESKCLOCK_PKG}/.DeskClock")
        # 等时钟 App 把 6 条 alarmTime 打完（实测 2~3s；关掉总开关时一条都不打，
        # 所以这里必须同时盯「有没有出现任何穆斯林时钟的日志」来判开关为 False）。
        out = _wait_clock_logcat(dev, timeout=8.0)
        signal = _muslim_clock_signal_text(out)
        pairs = _pairs_from_text(out)
        if signal is False:
            r.log("穆斯林时钟总开关是关的，时钟不会产出礼拜时刻，先交给开关修复")
            break
        if len(pairs) >= 5:
            break
        # logcat 没给出完整时刻（极少见：语言/ROM 差异），补一次控件树。
        # 注意 _dump_retry 已经压到 2 次且带熔断，读不到就立刻收，不纠缠。
        pairs = _clock_pairs_from_nodes(_dump_retry(dev, tries=2))
        if len(pairs) >= 5:
            break
        r.log(f"第 {attempt + 1} 次只拿到 {len(pairs)} 个礼拜时刻，重启时钟再试")

    if len(pairs) < 5:
        filled = _pairs_from_logcat(dev)
        if len(filled) > len(pairs):
            r.log(f"只拿到 {len(pairs)} 个，改用 logcat 的 alarmTime 补齐到 "
                  f"{len(filled)} 个")
            pairs = filled

    dev.key(KEY_BACK)
    time.sleep(0.6)
    dev.key(KEY_BACK)
    time.sleep(0.6)

    if pairs:
        r.ok("礼拜时刻：" + " / ".join(
            f"{PRAYER_CN.get(k, k)} {h:02d}:{mi:02d}" for k, (h, mi) in pairs.items()))
    return pairs, signal


_ALARM_TIME_RE = re.compile(r"MuslimAlarmFragment: alarmTime:\s*(\d{1,2}):(\d{2})")


def _wait_clock_logcat(dev: Device, timeout: float = 8.0) -> str:
    """轮询 logcat 直到时钟 App 把 6 条 alarmTime 打完（或超时）。

    一次 logcat -d 约 0.64s，比 dump 便宜一个数量级。这里按 0.5s 间隔读，
    一旦出现 6 条就立刻返回 —— 不用再等固定那 4 秒。
    """
    deadline = time.time() + timeout
    out = ""
    while True:
        try:
            out = _logcat_all(dev)
        except Exception:                 # noqa: BLE001
            out = ""
        if len(_ALARM_TIME_RE.findall(out)) >= 6:
            return out
        if time.time() >= deadline:
            return out
        # 一次 logcat 本身要 0.64s，这里只补 0.3s：实际轮询节奏 ~0.9s，
        # 比原来的 1.14s 更跟得上「时钟启动 2~3 秒就打完全部行」的节奏。
        deadline += dev._ctl_sleep(0.3)


def _pairs_from_text(out: str) -> dict[str, tuple[int, int]]:
    """从一段 logcat 文本里按首次出现顺序取 6 个时刻（纯函数）。"""
    seen: list[tuple[int, int]] = []
    for m in _ALARM_TIME_RE.finditer(out or ""):
        hm = (int(m.group(1)), int(m.group(2)))
        if hm not in seen:
            seen.append(hm)
        if len(seen) >= 6:
            break
    if len(seen) < 6:
        return {}
    return {key: seen[idx] for idx, (_n, key, _cn, _al) in enumerate(PRAYER_SLOTS)
            if key in PRAYER_KEYS and idx < len(seen)}


def _pairs_from_logcat(dev: Device) -> dict[str, tuple[int, int]]:
    """兜底：从 logcat 的 alarmTime 六行推「礼拜名 → 时刻」。

    时钟 App 每次启动都会按 clockname_1..6 的顺序打 6 条
    "MuslimAlarmFragment: alarmTime: HH:MM"（同日多轮打印会重复，按首次出现去重）。
    顺序与 PRAYER_SLOTS 一致：晨礼 / 日出 / 晌礼 / 晡礼 / 昏礼 / 宵礼。
    """
    try:
        return _pairs_from_text(_logcat_all(dev))
    except Exception:                     # noqa: BLE001
        return {}


def _slot_target(pair: tuple[int, int], lead_min: int) -> tuple[int, int, int]:
    """礼拜时刻往前推 lead_min 分钟，返回 (hour, minute, day)。

    第三个是 datetime.day：等 1 表示没跨到前一天，调用方靠它判断跨天。
    """
    h, mi = pair
    base = _dt.datetime(2000, 1, 1, h, mi) - _dt.timedelta(minutes=lead_min)
    return base.hour, base.minute, base.day


def _pick_prayer_target(pairs: dict[str, tuple[int, int]], prayer: str,
                        lead_min: int) -> tuple[int, int, str, str]:
    """按前端选的「礼拜时段」算目标时刻。

    prayer="auto"（或空）时取当天最早一个「减掉 lead_min 仍落在 10:00~23:59」
    的礼拜；指定了 fajr/dhuhr/asr/maghrib/isha 就只算那一个，算不出有效目标
    时直接抛错说明原因（比让规则静默拦掉好定位）。

    **不要用宿主机当前时间做「是否已过」的判断**：场景最后会把设备时间直接改成
    目标时刻，宿主几点跑都一样（早先版本加过这个判断，下午跑必然失败）。
    返回 (hour, minute, 礼拜时刻文案, 说明)；auto 没得选时返回 (0, 0, "", "")。
    """
    want = (prayer or "auto").strip().lower()
    if want not in PRAYER_KEYS:
        raise UiError(f"未知的礼拜时段 {prayer!r}，只能是 {'/'.join(PRAYER_KEYS)}")

    if want != "auto":
        pair = pairs.get(want)
        if pair is None:
            raise UiError(
                f"时钟主页没读到「{PRAYER_LABEL.get(want, want)}」的时刻。"
                f"读到的：{ {k: f'{v[0]:02d}:{v[1]:02d}' for k, v in pairs.items()} }。"
                "常见原因：①时钟 App 没有定位权限（城市「未知城市」、礼拜时间 --:--）；"
                "②穆斯林时钟总开关没开；③网络不通拿不到城市。")
        h, mi, day = _slot_target(pair, lead_min)
        label = f"{pair[0]:02d}:{pair[1]:02d}"
        if day != 1:
            raise UiError(
                f"{PRAYER_LABEL.get(want, want)} {label} 减 {lead_min} 分钟会跨到前一天"
                f"（{h:02d}:{mi:02d}），规则 ability 2 的时间窗算不出来，换个时段或调小提前量")
        if h < WINDOW_HOUR_MIN:
            raise UiError(
                f"{PRAYER_LABEL.get(want, want)} {label} 前 {lead_min} 分钟是 "
                f"{h:02d}:{mi:02d}，早于出卡时间窗 {WINDOW_HOUR_MIN}:00"
                f"~{WINDOW_HOUR_MAX}:59（规则 ability 2），换一个靠后的礼拜时段")
        return (h, mi, label,
                f"{PRAYER_LABEL.get(want, want)} {label} 前 {lead_min} 分钟")

    for key in PRAYER_SEQ:                 # 跳过日出，它不是礼拜
        pair = pairs.get(key)
        if pair is None:
            continue
        h, mi, day = _slot_target(pair, lead_min)
        if day != 1 or h < WINDOW_HOUR_MIN:
            continue
        label = f"{pair[0]:02d}:{pair[1]:02d}"
        return (h, mi, label,
                f"{PRAYER_LABEL[key]} {label} 前 {lead_min} 分钟")
    return (0, 0, "", "")


EVENT_LINE = 'onBusEvent:{"eventName":"WorshipModeEvent"}'
_SB_RE = re.compile(r"not match:sb=([0-9,]*)\s*,?\s*ruleId=(\d+)")


def _logcat_all(dev: Device) -> str:
    """取全量 logcat，不拼接 grep。

    在 adb shell 里拼上 "| grep xxx" 时整条命令行会被系统记进日志
    （I adbd: adbd service requested 'shell:logcat -d -b all | grep ...'），
    关键字因此出现在输出里，任何「输出里有这个字符串」的判断都会误判。
    """
    return dev.shell("logcat -d -b all") or ""


def _blocked_ability(dev: Device) -> str | None:
    """从 logcat 里解析本卡这次被哪个 ability 拦下（没有就返回 None）。

    日志原文：I/TAB.RuleManager: isRuleMatch AND not match:sb=2,29,15, ruleId=10098
    sb 是**本次评估经过**的 ability 序列，**最后一个是没通过的那个**。
    实测（2026-11-19）：MaxCountAbility 打 "value=3 count=3" 的那次，
    RuleManager 给的是 sb=2,29,15 —— 15 也在 sb 里且排在最后。早先误以为
    "sb 只列已通过的、第一个不在 sb 里的是失败项"，于是把这条读成 ability 21，
    让 run() 白白顺延日期重试（一次要 400+ 秒），实测踩过。
    """
    try:
        # 不能写成 "logcat -d -b all | grep 'not match:sb='"：整条命令行会被系统
        # 记进 logcat（I adbd: adbd service requested 'shell:...'），grep 的关键字
        # 因此出现在输出里，_event_fired 会误判成「事件已派发」（2026-11-19 实测踩过）。
        out = _logcat_all(dev)
    except Exception:                     # noqa: BLE001
        return None
    # 规则一旦真的派发过（parseRuleEntity:sendIntent ruleId=10098），说明本次是成功的；
    # 派发之后 RuleManager 往往还会再评估一次，那时「7 天间隔」必然不过，
    # 打出 not match:sb=2,29,15,43,21。那是成功之后的正常回响，不能当成拦截原因。
    if f"parseRuleEntity:sendIntent ruleId={RULE_ID}" in out:
        return None
    blocked = None
    for m in _SB_RE.finditer(out):
        if m.group(2) != RULE_ID:
            continue
        seq = [x.strip() for x in m.group(1).split(",") if x.strip()]
        if seq:
            blocked = seq[-1]               # 取最后一次评估的末位 = 失败项
    return blocked


def _event_fired(dev: Device) -> bool:
    """本次拨时间后，规则 10098 到底有没有被评估过（看 logcat 有没有 WorshipModeEvent）。

    为什么需要这个判定：ClockDataProvider 的 parseWorshipMode 用 MMKV
    worship_mode_time 做去重——同一天、同一场礼拜、同一个 _id 算出的 time
    与上次完全相同就**静默 return false**，不打任何日志、不发事件。于是
    「当天已经评估/展示过一次」时重复点一键运行，规则一次都不会被评估，
    _blocked_ability 也读不到 not match 行（返回 None），顺延重试就起不来。
    实测 2026-11-19：连跑两次，第二次 logcat 里连 parseWorshipMode 都没有。
    """
    try:
        out = _logcat_all(dev)
    except Exception:                     # noqa: BLE001
        return False
    return EVENT_LINE in out


# ── 出卡判定 ────────────────────────────────────────────────────────────
def _logcat_hits(dev: Device) -> tuple[int, int]:
    """返回 (worship show 次数, onCardExposed 次数)。"""
    try:
        out = dev.shell("logcat -d -b all") or ""
    except Exception:
        return 0, 0
    show = out.count(f"RuleFrequencyControl: sendTrackingBundle:intentId={INTENT} action=show")
    exposed = out.count(f"onCardExposed CardConfig[{INTENT}]")
    if exposed == 0:
        exposed = out.count(ATHENA)
    return show, exposed


def _wait_card_logcat(dev: Device, timeout: float) -> tuple[int, int]:
    """亮屏后轮询 logcat：一出现 show/exposed 就立刻返回，最多等 timeout 秒。

    2026-11-30 改：原来这里是一句 `time.sleep(wait_sec)` 死等 10 秒，等完才
    查一次 logcat。实测卡片多数在亮屏解锁后 2~4 秒就派发完了，死等等于每次
    白扔 6~8 秒；而 `logcat -d -b all` 只要 0.64 秒，轮询成本远低于固定等待。
    返回最后一次读到的 (show, exposed)，超时没出现就返回 (0, 0)。
    """
    deadline = time.time() + max(0.0, float(timeout))
    show = exposed = 0
    while True:
        show, exposed = _logcat_hits(dev)
        if show > 0 or exposed > 0:
            return show, exposed
        remain = deadline - time.time()
        if remain <= 0:
            return show, exposed
        # 暂停（_ctl_gate）堵住的秒数要加回 deadline，否则一暂停就把等待预算吃光。
        # 一次 logcat 0.64s，这里只补 0.3s，实际轮询节奏 ~0.9s —— 卡片多在解锁后
        # 2~4 秒派发，够用；再细也没意义，logcat 自身就有半秒成本。
        deadline += dev._ctl_sleep(min(0.3, remain))


def _locate_card(dev: Device, r: Runner, fast: bool = True,
                 flips: int = 2) -> "card_probe.CardHit | None":
    """在智慧建议轮播里认出这张卡，返回 CardHit（带 box，供抠图入库）。

    用 card_probe 的通用翻牌器而不是自己再写一套：它已经处理了
    「不在桌面先按 HOME」「灵动岛挡住先收起」「竖滑翻轮播」这些细节，
    并且返回的 `box` 正好是 main.py `_confirm_fn` 抠图要用的字段。

    2026-11-30：默认走 `find_card_fast`（~2.5s，只看当前屏 + 往后 3 张）。
    旧实现走 `find_card_anywhere`（6.7~10.5s，回首页 3.1s + 翻满轮播），
    而调用点前面刚解锁亮屏完、`ensure_home_before_confirm`
    也刚回过首页 —— 再回一次首页纯属重复劳动。认不到就走 logcat 兜底，
    不值得为一张截图多花 10 秒。
    """
    try:
        if fast:
            return card_probe.find_card_fast(dev, CARD_KEYWORDS, log=r.log,
                                             flips=flips)
        return card_probe.find_card_anywhere(dev, CARD_KEYWORDS, log=r.log)
    except UiError as exc:            # 翻不到不算失败，交给 logcat 兜底
        r.log(f"控件树里没翻到卡片：{exc}")
        return None
    except Exception as exc:          # noqa: BLE001
        r.log(f"识别卡片时出错（不影响 logcat 判定）：{exc}")
        return None


def _trigger_once(dev: Device, r: Runner, hour: int, minute: int,
                  off_sec: int, wait_sec: int, day_shift: int = 0,
                  base_date=None) -> dict:
    """把日期顺延 day_shift 天、时间拨到 hour:minute → 息屏 → 亮屏 → 解锁 → 判定出卡。

    day_shift 是绕开 ability 21（MinTimeInterval 间隔 7 天）的关键：同一天二次
    触发必然被「距上次展示不足 7 天」短路，实测 logcat（2026-11-19）：
    "TAB.MinTimeIntervalAbility: isAbilityMatch:value=7 type=DAY" →
    "TAB.RuleManager: isRuleMatch AND not match:sb=2,29,15,43,21, ruleId=10098"
    （sb 里 2/29/15/43 都过了，唯独卡在 21）。把日期顺延 ≥8 天再拨时间才能过。
    """
    # base_date 由调用方固定：多候选日期重试时，第一次已经把设备日期改掉了，
    # 若每次都重新读 device_date 再加 shift，偏移会累加（0→8→38 会变成 +46 天）。
    if base_date is None:
        base_date = device_date(dev)
    target_date = base_date + _dt.timedelta(days=day_shift)
    # ⚠️ 必须先清 logcat 再拨时间。TIME_SET 会让 deskclock 重算穆斯林闹钟行、
    # 内容观察者随后触发 checkMuslimClock/onBusEvent，**1 秒内**就打出
    # "parseWorshipMode:now=" + "WorshipModeEvent" + "isRuleMatch AND not match:sb=…"。
    # 早先把 logcat -c 放在拨时间之后，正好把这段证据洗掉，_blocked_ability 读空
    # 导致顺延重试不触发（2026-11-19 实测踩过）。
    dev.shell("logcat -c")
    time.sleep(0.3)

    r.step(f"把系统时间拨到 {target_date.isoformat()} {hour:02d}:{minute:02d}"
           + (f"（顺延 {day_shift} 天，绕开 7 天间隔频控）" if day_shift else ""))
    set_system_datetime(dev, r, target_date, hour, minute)

    r.step("息屏后再亮屏解锁，检查智慧建议卡片")
    dev.key(KEY_HOME)
    time.sleep(0.6)

    dev.stayon(False)
    time.sleep(0.3)
    dev.key(223)                      # KEYCODE_SLEEP
    _wait_screen_on(dev, False, timeout=2.0)
    time.sleep(off_sec)
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=3.0)
    time.sleep(1.2)
    _unlock_with_retries(dev, r, 3)
    dev.stayon(True)

    # 亮屏解锁后**轮询** logcat，而不是死等 wait_sec：实测卡片多数在解锁后
    # 2~4 秒就派发了，原来固定 `sleep(wait_sec)`=10 秒等于每次白等 6~8 秒。
    show, exposed = _wait_card_logcat(dev, wait_sec)
    log_hit = show > 0 or exposed > 0

    # 顺手认一眼卡片（拿到 CardHit 就直接当 pre_hit 交给 main.py 入库，
    # 省掉确认环节最长 90 秒的重扫）。分两档，别一上来就翻轮播：
    #   ① 零翻页：只看当前屏，1 次 dump（~2.4s）。没翻手机、没划轮播。
    #   ② 只有 logcat 说已派发、但当前屏没看到时才翻 2 张（+~4s）——
    #      这时卡片确实在生成，值得多花；否则（真的没出卡）立刻收，
    #      不把 3 次顺延重试各拖慢 6 秒。
    hit_obj = None
    if getattr(dev, "_dump_fail_until", 0.0) <= time.time():
        hit_obj = _locate_card(dev, r, flips=0)
        if hit_obj is None and log_hit:
            time.sleep(0.8)
            hit_obj = _locate_card(dev, r, flips=2)

    texts = [hit_obj.text] if hit_obj is not None else []
    hit = log_hit or hit_obj is not None
    if hit_obj is None and log_hit:
        r.log(f"logcat 显示已派发（show={show} exposed={exposed}），"
              "但控件树里还没翻到卡片，仍按已触发处理")
    blocked = None
    fired = False
    if not hit:
        # 没出卡时把「被哪条 ability 拦下」解析出来，run() 才能判断这次失败
        # 值不值得顺延日期重试（21/43 顺延能过，15 用满顺延也没用）。
        fired = _event_fired(dev)
        blocked = _blocked_ability(dev)
        if blocked:
            r.log(f"规则 {RULE_ID} 被 ability {blocked} 拦下："
                  f"{ABILITY_NAMES.get(blocked, '未知原因')}")
        elif not fired:
            r.log(f"规则 {RULE_ID} 这次根本没被评估：logcat 里没有 WorshipModeEvent"
                  "（同一场礼拜当天已经派发过，ClockDataProvider 用 worship_mode_time"
                  " 去重后静默返回）")
    return {"hour": hour, "minute": minute, "date": target_date.isoformat(),
            "shift": day_shift,
            "texts": texts, "show": show, "exposed": exposed, "hit": hit,
            "card": hit_obj,          # CardHit 或 None：给 run() 塞 pre_hit 用
            "blocked_ability": blocked, "event_fired": fired}


# ── TACS 意图定义自愈 ──────────────────────────────────────────────────
def _definition_present(dev: Device) -> bool:
    """TACS intent_definition_info 表里有没有本卡的意图行。

    端点 content://com.transsion.tcs.channel.provider/atomicCheckIntentId/
    <intentId> 返回 Row: 0 result=1（有行）/ result=0（缺行）。
    """
    try:
        out = dev.shell(f'content query --uri "{DEF_CHECK_URI}{INTENT}"')
    except Exception:
        return False
    return "result=1" in out


def _tacs_service_ids(dev: Device) -> list[str]:
    """从 logcat 里抓 TACS 的 TPK 服务清单（每次派发/开关检查都会打全量）。

    返回 serviceId 列表；抓不到就返回空列表（只用于日志诊断，不作判定）。
    """
    try:
        out = dev.shell("logcat -d -t 4000")
    except Exception:
        return []
    import re as _re
    for line in reversed(out.splitlines()):
        if "not in [" in line:
            m = _re.search(r"not in \[([^\]]*)\]", line)
            if m:
                return [x.strip() for x in m.group(1).split(",") if x.strip()]
        if "tpkConfigInfoList=[" in line:
            m = _re.search(r"tpkConfigInfoList=\[([^\]]*)\]", line)
            if m:
                return [x.strip() for x in m.group(1).split(",") if x.strip()]
    return []


def _ensure_tacs_ready(dev: Device, r: Runner) -> bool:
    """确保 TACS 侧本卡的意图定义行 + TPK 服务注册都在，缺了就重建。

    为什么需要（2026-11-19 X6765 实测的完整根因链）：TACS 的两张表都会被云端
    清单整表替换，而云端清单不含本卡——
      · intent_definition_info 缺 AITIPS_Worship_Mode 行 → 派发时
        "handleCreateOrUpdateIntent: filter by intentDefinition" 直接丢弃；
      · TPK 服务注册表缺 serviceId=18808（com.transsion.atomicbrain.aitips.
        worship_mode）→ 定义行补回来了也过不了下一道
        "filter by service not found, intentId="（实测 tpkConfig=null /
        pendingTpk=null / widgetService=null 三查全空，卡片永不出）。
    自愈机制：pm clear com.transsion.atomiccore 会把 MMKV 版本标记一起清掉
    （SP_KEY_ASSETS_TPK_VERSION / SP_KEY_INTENT_DEFINITION_VERSION），TACS
    下次启动的 Lwq;->r() 就从 APK assets 整表重建两张表。实测服务数
    137 → 156、18808 回归，意图定义 result=0 → result=1。
    **清的是 atomiccore（TACS 渲染层），不是 atomicbrain**——频控计数
    （ability 15 总 3 次 / 43 三十天 2 次 / 21 间隔 7 天）存在 atomicbrain，
    不会因为自愈被重置，也不需要恢复出厂。
    云端随时可能再替换删表，所以每次触发前都做（约 15 秒，保证幂等可靠）。
    """
    before = _definition_present(dev)
    ids_before = _tacs_service_ids(dev)
    r.step(f"重建 TACS 侧本卡注册（意图定义={'有' if before else '缺'}，"
           f"TPK 服务 {'有' if '18808' in ids_before else '缺失/未知'}）")
    # 两项都在就别重建了：pm clear + 等服务拉起是这里最大的一笔固定开销
    # （3s 静置 + 至少一轮查询），而重建本身是幂等的 —— 只有"缺"的时候
    # 才有必要付这笔钱。查不到 TPK（logcat 被 -c 清过）就按缺失处理，
    # 走原来的重建路径，行为不变。
    if before and "18808" in ids_before:
        r.log("TACS 侧意图定义与 TPK 服务 18808 都在，跳过重建")
        return True
    dev.shell(f"pm clear {TACS_PKG}")
    time.sleep(3.0)
    ok = False
    # 任意 content query 都会把 provider 进程拉起来（拉起即走启动重建）。
    # 2026-11-30：先查再睡（原来先睡 2s 再查），命中就少等 2 秒；间隔也从
    # 2.0 收到 1.2 —— 重建实测在 provider 拉起后 1 秒内就完成。
    for _ in range(15):
        if _definition_present(dev):
            ok = True
            break
        time.sleep(1.2)
    ids_after = _tacs_service_ids(dev)
    has_tpk = "18808" in ids_after
    r.log(f"TACS 重建完成：意图定义={'有' if ok else '仍缺'}，"
          f"TPK 服务={'有' if has_tpk else '未确认'}"
          f"（serviceId {len(ids_before)} → {len(ids_after)}）")
    if not has_tpk and ids_after:
        r.log("警告：服务清单里没有 18808，" + "派发可能仍被 filter by service not found 丢弃")
    return ok


# ── 主入口 ──────────────────────────────────────────────────────────────
ATOMIC_PKG = "com.transsion.atomicbrain"
ATOMIC_ACT = "com.transsion.atomicbrain/.MainActivity"


def _reset_freq_counter(dev: Device, r: Runner) -> bool:
    """清掉 atomicbrain 的频控计数（ability 15 总 3 次 / 43 三十天 2 次 / 21 间隔 7 天）。

    两步都不能省：
      1. `pm clear` 清数据 —— 计数存在 App 私有 MMKV/SharedPreferences 里，只有清数据能归零；
      2. 立刻 `am start -n .MainActivity` 把引擎重新拉起来 ——
         清完数据进程被杀，规则不会被加载，此时直接触发一定「没反应」。
         注意 `cmd package resolve-activity --brief com.transsion.atomicbrain`
         会返回 'No activity found'，必须显式写 .MainActivity。

    实测（2026-11-20）：清完拉起后 ability 15 的 count 立刻回 0，
    首次评估直接 match:sb=2,29,15,43,21, —— 也就是「重置后第一次一定能过」。
    正式环境只有恢复出厂才会重置，所以默认不走这条路。
    """
    dev.shell(f"pm clear {ATOMIC_PKG}")
    time.sleep(2.0)
    dev.shell(f"am start -n {ATOMIC_ACT}")
    ok = False
    for _ in range(10):
        time.sleep(1.5)
        if (dev.shell(f"pidof {ATOMIC_PKG}") or "").strip():
            ok = True
            break
    if ok:
        _prepare(dev, r)
        r.ok("频控已重置并重新拉起原子化引擎（正式环境不建议，正常只有恢复出厂才重置）")
    else:
        r.log("pm clear 之后没能拉起 atomicbrain，继续跑可能不会触发（结果里会体现）")
    return ok


def run(dev: Device | None = None, emit=None, *,
        lead_min: int = LEAD_MIN,
        hour: int | None = None, minute: int | None = None,
        off_sec: int = OFF_SEC, wait_sec: int = WAIT_CARD_SEC,
        day_shift: int | None = None,
        trigger_no: int = 1,
        prayer: str = "auto",
        reset_freq: bool = False,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """跑「开启礼拜模式」卡片。

    hour / minute 留空则自动从时钟 App 读礼拜时刻，再按 prayer 参数算目标时间
    （auto=当天最早可用的一次礼拜，也可指定 fajr/dhuhr/asr/maghrib/isha，
    都取「该礼拜前 lead_min 分钟」）。

    trigger_no 是前端「第几次触发」选项，直接把日期顺延到能过频控的位置：
    1 → 当天；2 → +8 天（过 ability 21 的 7 天间隔）；3 → +38 天（过 ability 43
    的 30 天 2 次）。day_shift 显式给了就优先用它（老接口/脚本兼容）。
    trigger_no=0（自动）按 1→2→3 顺序试，直到某次不再被 21/43 拦下。

    为什么需要这个参数：频控按「上次展示」累计，同一天再点「一键运行」
    必然被 ability 21 短路（2026-11-19 实测首次出卡后 1.7 小时内重跑即报
    「没等到卡片」）；前端把「第几次」交给用户选，就不会再撞同一个墙。
    触发窗口自带 TACS 意图定义自愈（_ensure_intent_definition）：云端清单
    整表替换会删掉 Worship 定义行、意图被 filter by intentDefinition 丢弃，
    自愈=语言翻转重启 TACS 从 assets 重建，每次都查、缺了才修。
    reset_freq=True 会 `pm clear com.transsion.atomicbrain` 清掉 3 次/30天2次
    频控（用户要求正常流程不该清，只有重置手机才重置，所以默认 False）。
    """
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    try:
        lead_min = int(lead_min)
    except (TypeError, ValueError):
        raise UiError(f"lead_min={lead_min!r} 不是整数")
    lo, hi = LEAD_MIN_RANGE
    if not (lo <= lead_min <= hi):
        raise UiError(f"提前量必须在 {lo}~{hi} 分钟之间（礼拜前 15~30 分钟才出卡），"
                      f"收到 {lead_min}")
    if not (3 <= off_sec <= 60):
        raise UiError("off_sec（息屏时长）必须在 3~60 秒之间")
    if not (3 <= wait_sec <= 90):
        raise UiError("wait_sec（解锁后等卡片）必须在 3~90 秒之间")
    # 「第几次触发」→ 日期顺延：0=自动（依次试 1/2/3），其余必须是 1/2/3。
    try:
        trigger_no = int(trigger_no or 0)
    except (TypeError, ValueError):
        raise UiError(f"trigger_no={trigger_no!r} 不是整数")
    if trigger_no not in (0, 1, 2, 3):
        raise UiError("第几次触发只能是 1 / 2 / 3（0=自动依次尝试）")
    if day_shift is None or str(day_shift).strip() == "":
        shifts = list(AUTO_SHIFTS) if trigger_no == 0 else [TRIGGER_NO_SHIFT[trigger_no]]
    else:
        try:
            day_shift = int(day_shift)
        except (TypeError, ValueError):
            raise UiError(f"day_shift={day_shift!r} 不是整数")
        if not (0 <= day_shift <= 180):
            raise UiError("day_shift（触发日期顺延）必须在 0~180 天之间")
        shifts = [day_shift]
        trigger_no = next((k for k, v in TRIGGER_NO_SHIFT.items() if v == day_shift), 0)
    # 表单送过来的是数字字符串（"0" / "1"），不能直接 bool()：bool("0") 是 True
    reset_freq = str(reset_freq).strip().lower() in ("1", "true", "yes", "on")

    prayer = (prayer or "auto").strip().lower()
    if prayer not in PRAYER_KEYS:
        raise UiError(f"未知的礼拜时段 {prayer!r}，只能是 {'/'.join(PRAYER_KEYS)}")

    result: dict = {
        "rule_id": RULE_ID, "intent": INTENT,
        "lead_min": lead_min, "day_shift": shifts[0],
        "trigger_no": trigger_no, "shifts": shifts,
        "prayer_slot": prayer,
        "reset_freq": bool(reset_freq),
    }

    try:
        _prepare(dev, r)
        dev.shell("settings put system screen_off_timeout 1800000")

        # 1) 国家必须 BD（规则 29）
        result["country"] = _check_country(dev, r)

        # 2) 定位权限（否则礼拜时间是 --:--，卡片永不出）
        _ensure_location_permission(dev, r)

        # 3) 礼拜模式必须关闭（规则 59）
        _ensure_worship_mode_off(dev, r)

        # 4) 时钟主页一次启动：拿「礼拜名→时刻」+ 穆斯林时钟总开关状态
        pairs, muslim_on = _read_clock_home(dev, r)
        result["prayer_times"] = {k: f"{h:02d}:{mi:02d}" for k, (h, mi) in pairs.items()}

        # 5) 穆斯林时钟必须打开；**已经是开的就直接过，不再点进设置页**
        _ensure_muslim_clock_on(dev, r, state=muslim_on)
        if not pairs:
            # 开关是关的时候时钟根本不产出时刻，开完再读一次
            pairs, _muslim_on2 = _read_clock_home(dev, r)
            result["prayer_times"] = {k: f"{h:02d}:{mi:02d}"
                                      for k, (h, mi) in pairs.items()}
        if not pairs:
            raise UiError(
                "时钟主页没解析出任何礼拜时刻。常见原因："
                "①时钟 App 缺定位权限 → 城市「未知城市」、礼拜时间 --:--"
                "（logcat: addMuslimsAlarms fail calendars null）；"
                "②穆斯林时钟总开关没开；③网络不通拿不到城市。")

        # 6) 可选：清频控
        if reset_freq:
            r.step("重置原子化频控计数（ability 15/21/43）")
            _reset_freq_counter(dev, r)

        # 7) 定目标时间：按 prayer 选的礼拜时段，往前推 lead_min 分钟
        if hour is None or minute is None:
            hh, mm, label, why = _pick_prayer_target(pairs, prayer, lead_min)
            if not hh and not mm:
                raise UiError(
                    f"没有可用的礼拜时刻能算出落在 {WINDOW_HOUR_MIN}:00~"
                    f"{WINDOW_HOUR_MAX}:59 出卡窗口内的目标（规则 ability 2），"
                    f"时段选的是 {PRAYER_LABEL.get(prayer, prayer)}。"
                    f"读到的时刻：{result['prayer_times']}。"
                    "换个靠后的礼拜时段（晌礼/晡礼/昏礼/宵礼）再试。")
            result["prayer"] = label
            r.log(f"目标：{why} → {hh:02d}:{mm:02d}")
        else:
            hh, mm = int(hour), int(minute)
            if not (WINDOW_HOUR_MIN <= hh <= WINDOW_HOUR_MAX):
                raise UiError(
                    f"规则 {RULE_ID} 的 ability 2 时间窗是 10:00~23:59，"
                    f"hour 必须在 {WINDOW_HOUR_MIN}~{WINDOW_HOUR_MAX}，收到 {hh}")
            result["prayer"] = "手动指定"
            r.log(f"手动指定目标时间 {hh:02d}:{mm:02d}")
        result["target"] = f"{hh:02d}:{mm:02d}"

        # 7) 断网 + 重建 TACS 侧本卡注册 + 拨时间息屏亮屏判定
        #    云端清单会整表替换 TACS 的意图定义表和 TPK 服务注册表，两张表
        #    都会丢掉本卡（前者 filter by intentDefinition、后者 filter by
        #    service not found）；触发窗口先断网防再次替换，再 pm clear
        #    atomiccore 让 TACS 启动时从 APK assets 整表重建（不动
        #    atomicbrain 的频控计数）。
        # 基准日期只取一次：后面多候选顺延都基于它算，避免读回被改过的日期
        # 导致偏移累加（0→8→38 会变成 +46 天）。
        base_date = device_date(dev)
        # settle 从 5 秒压到 2 秒：断网本来就有 ping 复核兜底，恢复网络
        # 后面也没有任何步骤依赖它（收口只回桌面截图），白等 5+5 秒没意义。
        disconnect_network(dev, r, settle=2.0)
        try:
            result["tacs_ready"] = _ensure_tacs_ready(dev, r)
            checks: list[dict] = []
            check: dict = {}
            for idx, shift in enumerate(shifts):
                check = _trigger_once(dev, r, hh, mm, off_sec, wait_sec, shift,
                                      base_date=base_date)
                checks.append(check)
                if check["hit"]:
                    break
                blocked = check.get("blocked_ability")
                more = idx + 1 < len(shifts)
                if blocked in RETRY_BLOCK_ABILITIES and more:
                    r.log(f"第 {idx + 1} 次（顺延 {shift} 天）被 ability {blocked} 拦下："
                          f"{ABILITY_NAMES.get(blocked, '')} → 换下一个候选日期再试")
                    continue
                # 事件压根没派发（同日重复评估被 ClockDataProvider 的
                # worship_mode_time 去重静默挡掉）同样要顺延：换到别的日期后
                # getClockTime(h,m) 算出的毫秒必然不同，去重就失效、事件会派发。
                if not check.get("event_fired") and more:
                    r.log(f"第 {idx + 1} 次（顺延 {shift} 天）规则没被评估（同日重复），"
                          "换下一个候选日期再试")
                    continue
                break
            result["checks"] = checks
            result["day_shift"] = check.get("shift", shifts[0])
            result["trigger_date"] = check.get("date")
            result["blocked_ability"] = check.get("blocked_ability")
        finally:
            restore_network(dev, r, settle=2.0)

        # 收口：回桌面首页再判定（和智能路况一样，避免停在别的分页）
        ensure_home_before_confirm(dev, r)

        r.step("确认「开启礼拜模式」卡片")
        hit_ok = bool(check["hit"])
        found = check.get("card")      # _trigger_once 里已经认到的就直接复用
        if hit_ok and found is not None:
            r.pre_hit = found
            r.log(f"已认出卡片：{found.where} / 「{found.text}」"
                  f"（关键词 {found.keyword}，box={found.box}）")
        elif hit_ok:
            # 场景自己先认到卡 → 放进 pre_hit，main.py 的 _confirm_fn 看到
            # 就直接抠图入库，不再回桌面重扫最长 90 秒（会把轮播划走）。
            found = _locate_card(dev, r)
            if found is not None:
                r.pre_hit = found
                r.log(f"已认出卡片：{found.where} / 「{found.text}」"
                      f"（关键词 {found.keyword}，box={found.box}）")
            else:
                r.log("logcat 显示已派发，但控件树没翻到卡片；仍按已触发处理")
        r.shot("桌面")
        if emit:
            emit({
                "t": "card", "no": r._no, "ok": hit_ok,
                "scenario": "worship_mode",
                "text": (found.text if found is not None
                         else (check["texts"][0] if check["texts"]
                               else f"礼拜模式卡片（show={check['show']}）")),
                "keyword": (found.keyword if found is not None else ATHENA),
                "where": (found.where if found is not None else "智慧建议轮播"),
                "has_shot": False,
            })
        if hit_ok:
            # 交给 main.py 的 _confirm_fn 收口：它看到上面塞的 pre_hit 就直接
            # 抠图 + 写卡片库，不再回桌面重扫（重扫最长 90 秒，且会把轮播划走）。
            # 漏掉这一步的后果实测过：卡片确实出过、confirmed_ok 却是 None，
            # /api/cards 里也没有这条 —— 前端永远拿不到实拍图。
            if not r.confirm():
                r.log("确认环节返回 False，但卡片已出，仍按成功处理")
        if not hit_ok:
            blocked = check.get("blocked_ability")
            if blocked in RETRY_BLOCK_ABILITIES:
                # 21/43 是「日期不够远」型频控：明确告诉用户该选第几次触发
                cur = check.get("shift") or 0
                want_no = next((k for k, v in sorted(TRIGGER_NO_SHIFT.items(),
                                                     key=lambda kv: kv[1]) if v > cur), 3)
                raise UiError(
                    f"{hh:02d}:{mm:02d} 没等到「启用礼拜模式」卡片——规则 {RULE_ID} "
                    f"被 ability {blocked} 拦下：{ABILITY_NAMES.get(blocked, '')}。"
                    f"这是频控（不是链路问题）：频控按「上次展示」累计，"
                    f"distance 不够就不会再派发。把前端的「第几次触发」改成 "
                    f"{want_no}（日期顺延 {TRIGGER_NO_SHIFT.get(want_no, 38)} 天）"
                    "再点一键运行即可；也可以先 pm clear com.transsion.atomicbrain "
                    "重置计数，但正式环境不建议（正常只有恢复出厂才重置）。")
            if blocked is None and not check.get("event_fired"):
                raise UiError(
                    f"{hh:02d}:{mm:02d}（顺延 {result.get('day_shift', 0)} 天）规则 {RULE_ID} "
                    "根本没被评估：logcat 里没有 WorshipModeEvent。"
                    "ClockDataProvider 用 MMKV worship_mode_time 去重——同一天、同一场礼拜、"
                    "同一个闹钟 _id 算出的毫秒与上次完全相同时会静默不发事件。"
                    "把前端的「第几次触发」改成下一个序号（或 0=自动）再点一键运行。")
            if blocked == "22":
                raise DailyQuotaFull(f"规则 {RULE_ID} 当日额度已满")
            if blocked == "15":
                raise UiError(
                    f"{hh:02d}:{mm:02d} 没等到「启用礼拜模式」卡片——规则 {RULE_ID} "
                    "被 ability 15 拦下：总共 3 次的额度已经用满。这条顺延日期也过不了"
                    "（它是总次数，不是间隔），只能换一台没触发过的设备、恢复出厂，"
                    "或 pm clear com.transsion.atomicbrain 重置计数（正式环境不建议）。")
            raise UiError(
                f"{hh:02d}:{mm:02d} 没等到「启用礼拜模式」卡片。常见原因："
                "①礼拜模式没关（ability 59 要求 0）；"
                "②OOBE 国家不是 BD（ability 29）；"
                "③时钟缺定位权限 → 礼拜时间全 --:--（logcat: "
                "addMuslimsAlarms fail calendars null）；"
                "④频控拦下——最常见是 21 间隔 7 天：同一天二次触发必被短路"
                "（ability 15 总共 3 次 / 43 三十天 2 次 / 21 间隔 7 天，"
                "这些计数只有恢复出厂或 pm clear com.transsion.atomicbrain "
                "才重置），重触发把 day_shift 调到 ≥8 顺延日期绕开间隔"
                "（第 3 次要等首秀 30 天后，day_shift≈38）；"
                "⑤时间不在 10:00~23:59；"
                "⑥TACS 意图定义缺行——云端清单整表替换删掉 Worship 行后，"
                "意图被 filter by intentDefinition 丢弃（本场景已内置自愈："
                "触发前查 atomicCheckIntentId，缺行就翻语言重启 TACS 从 assets "
                "重建；若自愈后仍缺，看 logcat toIntentDefinition 的过滤维度）。")
        r.ok("已确认「开启礼拜模式」卡片")
    finally:
        try:
            dev.stayon(True)
        except Exception:
            pass

    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["triggered"] = True
    result["summary"] = (
        f"完成。国家 {result.get('country')} → 礼拜模式关闭 → 穆斯林时钟开启 → "
        f"时间拨到 {result.get('trigger_date')} {result.get('target')}"
        f"（{result.get('prayer')}）→ "
        f"息屏亮屏解锁，智慧建议轮播出现「启用礼拜模式」卡片"
        f"（规则 {RULE_ID}）。"
        + (f"本次按「第 {trigger_no} 次触发」顺延 {result.get('day_shift')} 天。"
           if trigger_no else ""))
    return result


if __name__ == "__main__":
    import sys

    lead = int(sys.argv[1]) if len(sys.argv) > 1 else LEAD_MIN
    try:
        out = run(emit=_cli_emit, lead_min=lead)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
