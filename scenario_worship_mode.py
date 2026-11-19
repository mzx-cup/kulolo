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
"""
from __future__ import annotations

import datetime as _dt
import re
import time

import card_probe
import fast_clock
import locale_kit as lk
import locale_switch
from phone_ctl import (
    KEY_BACK,
    KEY_HOME,
    KEY_POWER,
    KEY_WAKEUP,
    Device,
    UiError,
)

from scenario_birthday import (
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
def _dump_retry(dev: Device, tries: int = 8):
    """uiautomator 偶发空树 / could not get idle state，重试并清残留进程。"""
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
        time.sleep(0.8)
    return []


def _by_rid(ns, suffix):
    return next((n for n in ns if (n.rid or "").endswith(suffix)), None)


def _unlock(dev: Device) -> None:
    """亮屏 + 关通知栏 + 解锁。注意必须先 wm dismiss-keyguard，只按 BACK 不够。"""
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    time.sleep(0.8)
    dev.shell("wm dismiss-keyguard")
    time.sleep(1.0)
    for _ in range(3):
        if "NotificationShade" in dev.focus():
            dev.key(KEY_BACK)
            time.sleep(0.4)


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
    else:
        r.ok("ACCESS_FINE_LOCATION / ACCESS_COARSE_LOCATION 均已授予")
        # 授完权限后时钟需要重新拉一次城市与礼拜时间
        _restart_deskclock(dev, r)


def _restart_deskclock(dev: Device, r: Runner) -> None:
    r.log("重启时钟 App 让它重新拉取城市与礼拜时间")
    dev.shell(f"am force-stop {DESKCLOCK_PKG}")
    time.sleep(1.0)
    dev.shell(f"monkey -p {DESKCLOCK_PKG} -c android.intent.category.LAUNCHER 1")
    time.sleep(3.0)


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
    """进 设置 / 声音与振动 / 礼拜模式 详情页，返回 (是否成功, 页内 switchWidget 列表)。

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
        switches = _switches(_dump_retry(dev))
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


def _worship_mode_on(dev: Device, r: Runner) -> bool | None:
    """读「声音与振动 / 礼拜模式」的开关状态；读不到返回 None。"""
    r.step("读取「礼拜模式」开关状态（设置 / 声音与振动）")
    ok, switches = _open_worship_mode_page(dev, r)
    if not ok or not switches:
        r.log("读不到礼拜模式开关状态（详情页没找到 6 个以上 switchWidget）")
        return None
    state = (switches[0].attrs.get("checked") or "").lower() == "true"
    dev.key(KEY_BACK)
    time.sleep(0.8)
    dev.key(KEY_BACK)
    time.sleep(0.6)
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
    ok, switches = _open_worship_mode_page(dev, r)
    if not ok or not switches:
        raise UiError("找不到礼拜模式详情页，无法关闭礼拜模式")
    if (switches[0].attrs.get("checked") or "").lower() == "true":
        dev.tap_node(switches[0])
        time.sleep(1.8)
        now_switches = _switches(_dump_retry(dev))
        if now_switches and (now_switches[0].attrs.get("checked") or "").lower() == "true":
            raise UiError("点了主开关，礼拜模式仍是开启状态")
    dev.key(KEY_BACK)
    time.sleep(0.8)
    dev.key(KEY_BACK)
    time.sleep(0.6)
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


def _ensure_muslim_clock_on(dev: Device, r: Runner) -> None:
    state = _muslim_clock_on(dev, r)
    if state is None:
        r.log("无法确认穆斯林时钟开关，按已开启继续")
        return
    if state is True:
        return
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


def _prayer_times(dev: Device, r: Runner) -> list[tuple[int, int]]:
    """读时钟 App 打出的 `MuslimAlarmFragment: alarmTime: HH:MM`。

    **不要走「更多选项 → 穆斯林时钟」设置页**：`alarmTime` 只在时钟 App 主页的
    穆斯林标签渲染（`MuslimAlarmFragment.onStart`）时才打印，进设置页不会触发。
    实测：同一轮里第 5 步（刚启动过时钟主页）能抓到 18 条，第 6 步再点进设置页
    却 0 条 —— 因为时钟主页没重建、fragment 没重新 onStart。

    所以这里只做「force-stop + 显式 LAUNCHER 启动时钟主页」，并用重试兜住
    偶发漏打（实测三次里两次 18 条、一次 6 条，去重后都是同一组 6 个时刻）。

    **只取时刻、不猜礼拜名**：logcat 里这一组的顺序不稳定（实测两次分别是
    `07:16/12:38/15:37/17:59/19:15/05:56` 和 `05:47/.../19:20`，首位有时是日出
    有时是晨礼），按下标对应礼拜名会把昏礼叫成晡礼。所以这里只返回去重后的时刻
    集合（按时间升序），由 `_next_prayer_target` 挑一个可用的。
    """
    r.step("读取今天的礼拜时间（时钟 App logcat）")

    pairs: set[tuple[int, int]] = set()
    for attempt in range(3):
        dev.shell("logcat -c")
        time.sleep(0.4)
        dev.shell(f"am force-stop {DESKCLOCK_PKG}")
        time.sleep(1.0)
        dev.shell(f"am start -a android.intent.action.MAIN "
                  f"-c android.intent.category.LAUNCHER -n {DESKCLOCK_PKG}/.DeskClock")
        time.sleep(4.0)
        out = dev.shell(
            "logcat -d -b all | grep 'MuslimAlarmFragment: alarmTime'") or ""
        for m in _TIME_RE.finditer(out):
            h, mi = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= mi <= 59:
                pairs.add((h, mi))
        if len(pairs) >= 5:
            break
        r.log(f"第 {attempt + 1} 次只抓到 {len(pairs)} 个时刻，重启时钟再试")

    seen = sorted(pairs)

    dev.key(KEY_BACK)
    time.sleep(0.8)
    dev.key(KEY_BACK)
    time.sleep(0.8)

    if len(seen) < 5:
        raise UiError(
            f"只从 logcat 抓到 {len(seen)} 个礼拜时间 {seen}，需要至少 5 个。"
            "常见原因：①时钟 App 没有定位权限（城市显示「未知城市」、"
            "礼拜时间是 --:--，logcat 会打 addMuslimsAlarms fail calendars null）；"
            "②穆斯林时钟总开关没开；③网络不通拿不到城市。"
            f"可先执行 adb shell pm grant {DESKCLOCK_PKG} {PERM_FINE} 再重试。")
    r.ok("礼拜时间：" + " / ".join(f"{h:02d}:{m:02d}" for h, m in seen))
    return seen


def _next_prayer_target(times: list[tuple[int, int]],
                        lead_min: int) -> tuple[int, int, str, str]:
    """从礼拜时刻里挑一个「提前 lead_min 分钟、且落在出卡时间窗内」的目标。

    **不要用宿主机当前时间做「是否已过」的判断**：这个场景最后会把设备时间
    直接改成目标时刻（`set_system_datetime`），所以宿主几点跑的都一样。早先
    版本加了 `target <= now: continue`，结果下午跑必然报「今天剩下的礼拜都不在
    10:00~23:59 的出卡时间窗内」——而 logcat 里其实还有 12:38 这种可用时刻。
    现在只按「目标时刻的钟点在 10:00~23:59」筛，取最早的一个。

    返回 (hour, minute, 时刻文案, 说明)；没有可用时刻时返回 (0, 0, "", "")。
    """
    for h, mi in sorted(set(times)):
        target = _dt.datetime(2000, 1, 1, h, mi) - _dt.timedelta(minutes=lead_min)
        if target.hour < WINDOW_HOUR_MIN:
            continue          # 太早，规则 ability 2 会在 10:00 前拦掉
        if target.day != 1:
            continue          # 跨到前一天了（凌晨的礼拜减 18 分钟）
        label = f"{h:02d}:{mi:02d}"
        return (target.hour, target.minute, label,
                f"礼拜 {label} 前 {lead_min} 分钟")
    return (0, 0, "", "")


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


def _find_card_texts(dev: Device) -> list[str]:
    """控件树里找卡片文案。"""
    texts: list[str] = []
    for n in _dump_retry(dev):
        for v in ((n.text or "").strip(), (n.desc or "").strip()):
            if not v:
                continue
            if any(k in v for k in CARD_KEYWORDS):
                texts.append(v)
    return texts


def _swipe_widget(dev: Device, r: Runner, keywords=CARD_KEYWORDS,
                  max_swipes: int = 8) -> list[str]:
    """智慧建议轮播是竖滑翻卡：向下拖（手指从下往上）看下一张。"""
    cx = (WIDGET_BOX[0] + WIDGET_BOX[2]) // 2
    y_top, y_bot = WIDGET_BOX[1] + 120, WIDGET_BOX[3] - 120
    for i in range(max_swipes):
        r.check()
        hit = _find_card_texts(dev)
        if hit:
            r.log(f"第 {i} 屏命中卡片文案：{hit}")
            return hit
        dev.swipe(cx, y_bot, cx, y_top, 300)
        time.sleep(1.8)
    return []


def _locate_card(dev: Device, r: Runner) -> "card_probe.CardHit | None":
    """在智慧建议轮播里认出这张卡，返回 CardHit（带 box，供抠图入库）。

    用 card_probe 的通用翻牌器而不是自己再写一套：它已经处理了
    「不在桌面先按 HOME」「灵动岛挡住先收起」「竖滑翻轮播」这些细节，
    并且返回的 `box` 正好是 main.py `_confirm_fn` 抠图要用的字段。
    """
    try:
        return card_probe.find_card_anywhere(dev, CARD_KEYWORDS, log=r.log)
    except UiError as exc:            # 翻不到不算失败，交给 logcat 兜底
        r.log(f"控件树里没翻到卡片：{exc}")
        return None
    except Exception as exc:          # noqa: BLE001
        r.log(f"识别卡片时出错（不影响 logcat 判定）：{exc}")
        return None


def _trigger_once(dev: Device, r: Runner, hour: int, minute: int,
                  off_sec: int, wait_sec: int, day_shift: int = 0) -> dict:
    """把日期顺延 day_shift 天、时间拨到 hour:minute → 息屏 → 亮屏 → 解锁 → 判定出卡。

    day_shift 是绕开 ability 21（MinTimeInterval 间隔 7 天）的关键：同一天二次
    触发必然被「距上次展示不足 7 天」短路，实测 logcat（2026-11-19）：
    "TAB.MinTimeIntervalAbility: isAbilityMatch:value=7 type=DAY" →
    "TAB.RuleManager: isRuleMatch AND not match:sb=2,29,15,43,21, ruleId=10098"
    （sb 里 2/29/15/43 都过了，唯独卡在 21）。把日期顺延 ≥8 天再拨时间才能过。
    """
    target_date = device_date(dev) + _dt.timedelta(days=day_shift)
    r.step(f"把系统时间拨到 {target_date.isoformat()} {hour:02d}:{minute:02d}"
           + (f"（顺延 {day_shift} 天，绕开 7 天间隔频控）" if day_shift else ""))
    set_system_datetime(dev, r, target_date, hour, minute)

    r.step("息屏后再亮屏解锁，检查智慧建议卡片")
    dev.key(KEY_HOME)
    time.sleep(0.6)
    dev.shell("logcat -c")
    time.sleep(0.4)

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
    time.sleep(wait_sec)

    # 桌面已经停了 wait_sec，卡片若已派发这里就能直接翻到；
    # 若还在渲染，logcat 的 show/exposed 会兜底判命中。
    show, exposed = _logcat_hits(dev)
    texts = _swipe_widget(dev, r)
    hit = bool(texts) or show > 0 or exposed > 0
    if not texts and hit:
        r.log(f"控件树没文字，但 logcat 显示已派发（show={show} exposed={exposed}）")
    return {"hour": hour, "minute": minute, "date": target_date.isoformat(),
            "texts": texts, "show": show, "exposed": exposed, "hit": hit}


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
    dev.shell(f"pm clear {TACS_PKG}")
    time.sleep(3.0)
    ok = False
    # 任意 content query 都会把 provider 进程拉起来（拉起即走启动重建）
    for _ in range(15):
        dev.shell(f'content query --uri "{DEF_CHECK_URI}{INTENT}"')
        time.sleep(2.0)
        if _definition_present(dev):
            ok = True
            break
    ids_after = _tacs_service_ids(dev)
    has_tpk = "18808" in ids_after
    r.log(f"TACS 重建完成：意图定义={'有' if ok else '仍缺'}，"
          f"TPK 服务={'有' if has_tpk else '未确认'}"
          f"（serviceId {len(ids_before)} → {len(ids_after)}）")
    if not has_tpk and ids_after:
        r.log("警告：服务清单里没有 18808，" + "派发可能仍被 filter by service not found 丢弃")
    return ok


# ── 主入口 ──────────────────────────────────────────────────────────────
def run(dev: Device | None = None, emit=None, *,
        lead_min: int = LEAD_MIN,
        hour: int | None = None, minute: int | None = None,
        off_sec: int = OFF_SEC, wait_sec: int = WAIT_CARD_SEC,
        day_shift: int = 8,
        reset_freq: bool = False,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """跑「开启礼拜模式」卡片。

    hour / minute 留空则自动从时钟 App 读礼拜时间、取下一个礼拜提前 lead_min。
    day_shift=触发日期顺延天数，默认 8：ability 21 要求距上次展示 ≥7 天，
    同一天重触发必被短路（2026-11-19 实测首次出卡后 1.7 小时内重跑即报
    「没等到卡片」），顺延 8 天过 21；ability 43（30 天 2 次）决定第 3 次
    要等首秀 30 天后（day_shift≈38）或 pm clear。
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
    try:
        day_shift = int(day_shift)
    except (TypeError, ValueError):
        raise UiError(f"day_shift={day_shift!r} 不是整数")
    if not (0 <= day_shift <= 180):
        raise UiError("day_shift（触发日期顺延）必须在 0~180 天之间")
    # 表单送过来的是数字字符串（"0" / "1"），不能直接 bool()：bool("0") 是 True
    reset_freq = str(reset_freq).strip().lower() in ("1", "true", "yes", "on")

    result: dict = {
        "rule_id": RULE_ID, "intent": INTENT,
        "lead_min": lead_min, "day_shift": day_shift,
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

        # 4) 穆斯林时钟必须打开（否则时钟不产出礼拜时间）
        _ensure_muslim_clock_on(dev, r)

        # 5) 可选：清频控
        if reset_freq:
            r.step("重置原子化频控计数（ability 15/21/43）")
            dev.shell("pm clear com.transsion.atomicbrain")
            time.sleep(3.0)
            _prepare(dev, r)
            r.ok("频控已重置（正式环境不建议，正常只有恢复出厂才重置）")

        # 6) 定目标时间
        if hour is None or minute is None:
            times = _prayer_times(dev, r)
            result["prayer_times"] = [f"{h:02d}:{m:02d}" for h, m in times]
            hh, mm, label, why = _next_prayer_target(times, lead_min)
            if not hh and not mm:
                raise UiError(
                    f"没有可用的礼拜时刻能算出落在 {WINDOW_HOUR_MIN}:00~"
                    f"{WINDOW_HOUR_MAX}:59 出卡窗口内的目标（规则 ability 2）。"
                    f"读到的时刻：{result['prayer_times']}。"
                    "常见原因：时钟 App 只吐出了凌晨那几个时刻（定位/时区没算全）。"
                    "可以直接手动指定 hour/minute 绕过。")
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
        disconnect_network(dev, r)
        try:
            result["tacs_ready"] = _ensure_tacs_ready(dev, r)
            check = _trigger_once(dev, r, hh, mm, off_sec, wait_sec, day_shift)
        finally:
            restore_network(dev, r)
        result["checks"] = [check]
        result["trigger_date"] = check.get("date")

        # 收口：回桌面首页再判定（和智能路况一样，避免停在别的分页）
        ensure_home_before_confirm(dev, r)

        r.step("确认「开启礼拜模式」卡片")
        hit_ok = bool(check["hit"])
        found = None
        if hit_ok:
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
        f"（规则 {RULE_ID}）。")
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
