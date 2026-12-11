"""停电省电建议卡片（KPLC Power Outage Saving）触发场景。

对应 atomicbrain 规则 **64380**（`AITIPS_Power_outage_saving`，intent 与预警卡相同
`transsion.intent.aitips.AITIPS_Power_outage`，卡片由 `businessData.tvTitle` 区分）：

  33  TimeSlotAbility        时段触发（0 = 到点触发）
  29  CountryAbility         国家必须 CONTAIN "KE"
  51  ChargingAbility         **不在充电**（values ["false"]）
  31  BatteryAbility          电量 ≤ 49%

同族 `conflict_group: kplc_power_outage_active`（三张停电卡互斥，先到的把后来的
DROP 掉），所以触发恢复卡前必须先 `dumpsys battery reset` 清掉省电卡的电池 mock，
否则省电卡会一直先出、恢复卡被 `blocked by conflict_group, scenario=RESTORATION`。

流程（真实链路，无直投兜底）：
  保网络 → 装 TransAtomicBrain → 时区内罗毕 + 国家 KE → 系统时间调到目标日 12:29 →
  pm clear atomiccore + atomicbrain → **断网**（否则 atomicbrain 启动后 50~60 秒就会
  异步拉 KPLC 公告，把下面注入的缓存覆盖掉）→ 写 brain_SP 的 kplc_* 缓存
  （一条 county="KE-30" 的公告，时间窗覆盖触发时刻）→ 走 DebugService 的 query
  通道注入 BATTERY_LEVEL=30 / BATTERY_CHARGER=false → 时间调到 12:30 →
  息屏 10 秒 → 亮屏上滑解锁 → 出卡。

历史备注：旧版走的是 `com.transsion.atomicbrain/.debug.Test` 调试页
（`et_kplc_area` / `btn_mock_battery_30` / `btn_kplc_query`）。这个 Activity
在 X6765 的 atomicbrain 17.00.00.124 上**根本不存在**，那套流程早就点不动了；
相关函数保留只是因为 `scenario_smart_traffic` 还在用 `open_debug_page`。

**两个真机踩出来的前提**：
1. **`dumpsys battery set` 对 atomicbrain 无效** —— 它读的是自己 DataProvider 的
   缓存，只能用 DebugService 的 query 通道（`action_type=query` + `data_type=BATTERY_LEVEL`）。
2. **注入的 KPLC 缓存必须断网才保得住**；跑完要记得把 wifi/data 开回来。
"""
from __future__ import annotations

import base64
import datetime as _dt
import json
import re
import time

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

import card_inject
from scenario_atomic_mock import (
    ATOMIC_ACTIVITY,
    ATOMIC_PACKAGE,
    ensure_installed,
)
from scenario_birthday import (
    Runner,
    _cli_emit,
    _unlock_with_retries,
    _wait_screen_on,
    ensure_home_before_confirm,
    set_system_datetime,
)
import brain_mmkv
from scenario_power_outage import (
    ATOMIC_CORE_PKG,
    COUNTRY,
    TIMEZONE,
    _clear_atomic,
    _ensure_network,
    _inject_county,
    _set_timezone,
    ensure_region_snapshot,
    restore_region_after_run,
)

# KPLC 调试区（TransAtomicBrain 17.11.00.104 起的 debug 页）
RID_KPLC_AREA = "com.transsion.atomicbrain:id/et_kplc_area"
RID_KPLC_DATE = "com.transsion.atomicbrain:id/et_kplc_date"
RID_KPLC_QUERY = "com.transsion.atomicbrain:id/btn_kplc_query"
RID_KPLC_RESULT = "com.transsion.atomicbrain:id/text_kplc_result"
RID_KPLC_LOG = "com.transsion.atomicbrain:id/text_kplc_log"
RID_MOCK_BATTERY = "com.transsion.atomicbrain:id/btn_mock_battery_30"

# 默认区域：MATASIA（内罗毕）。2026-09-18 该区有一条
# area="MATASIA, OLOIKA, NKOROI" / 05:30~14:00 UTC(=08:30~17:00 EAT) 的公告，
# 12:30 落在停电区间内 → 省电卡；16:30 落在结束前 2 小时 → 恢复卡。
KPLC_AREA = "MATASIA"
DEFAULT_YEAR = 2026
DEFAULT_MONTH = 9
DEFAULT_DAY = 18
OUTAGE_DEBUG_APK = (r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk"
                    r"\TransAtomicBrain_full_signed.apk")
OUTAGE_DEBUG_VERSION = 171100104
# 先把时间设到 12:29（debug 页日期框会取当天），mock 完再拨到 12:30 触发
SETUP_HOUR = 12
SETUP_MIN = 29
TRIGGER_HOUR = 12
TRIGGER_MIN = 30
OFF_SECONDS = 10
WAIT_CARD_SEC = 90

# 电池 mock：规则 31 要求 ≤49%，用户指定 30
MOCK_LEVEL = 30

# KPLC 查询的成功判据：结果框必须出现「共 N 条记录」且 N>=1。
# 只看「结果非空、不含失败字样」是不够的 —— 接口正常但当天没公告时，结果框写的是
# 「未查询到停电记录 (area=MATASIA, date=2026-12-10)」，日志写「查询成功: 0 条记录」，
# 这种「查询成功但零条」如果被当成成功，后面就只能白等 90 秒再报「没看到卡片」，
# 根本看不出是公告没查到。
KPLC_OK_RE = re.compile(r"共\s*(\d+)\s*条记录")
KPLC_FAIL_MARKERS = ("未查询到", "查询异常", "失败", "异常", "错误",
                     "Chain validation", "TIME_OUT", "timeout", "超时")
# 查询失败要「等一会再查」而不是立刻抛错：证书校验/网络抖动在真机上都遇到过。
KPLC_QUERY_ROUNDS = 3
KPLC_QUERY_WAIT_SEC = 20.0
KPLC_RETRY_GAP_SEC = 8.0

# 卡片文案（中/英/阿）—— 注意「省电」不能和「电力恢复」混
SAVING_HINTS_ZH = ("省电建议", "开启省电模式", "省电模式", "建议您及时开启省电")
SAVING_HINTS_EN = ("power saving", "battery saver", "save power", "power-saving",
                   "enable power saving")
SAVING_HINTS_AR = ("توفير الطاقة", "توفير البطارية", "وضع توفير", "توفير الكهرباء", "توفير")
# logcat 里的 tvTitle 会被日志系统截断成 `توفير ال***`，所以匹配时要用短词
SAVING_LOG_HINTS_AR = ("توفير",)

# ── 直投主路（mode=mock）──────────────────────────────────────────────
#
# `com.transsion.atomicbrain.aitips.power_outage.tpk`（serviceId 64379）里
# **三个 page 就是这三张停电卡**，省电建议与电力恢复不是另外的 TPK：
#   pages/index.json     tvTitle=停电预警   tvDate/tvTimeRange/tvSubtitle/tvSource
#   pages/index_v2.json  tvTitle=省电建议   tvDescription/tvPowerSave
#   pages/index_v3.json  tvTitle=电力恢复时间 tvTimeRange/tvSubtitle/tvSource
# 所以只要在载荷顶层加 `cardData.pageId`，就能跳过规则引擎直接把这套卡投出来 ——
# 不用 root、不用 KPLC 公告、不用改时区、不用 mock 电量、不用息屏解锁。
PAGE_SAVING = "index_v2.json"
PAGE_RESTORE = "index_v3.json"
SAVING_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "省电建议",
        "tvDescription": "当前所在区域处于停电，建议您及时开启省电模式以保障日常使用。",
        "tvPowerSave": "开启省电模式",
    },
    "en": {
        "tvTitle": "Power saving",
        # 英文整句太长会被 TPK 截成省略号，压到一句短语
        "tvDescription": "Outage nearby. Turn on power saving.",
        "tvPowerSave": "Turn on",
    },
    "ar": {
        "tvTitle": "توفير الطاقة",
        "tvDescription": "انقطاع قريب. فعّل توفير الطاقة.",
        "tvPowerSave": "تشغيل",
    },
}


def saving_texts(lang: str) -> dict[str, str]:
    """按语言取直投用的渲染字段（大小写/缺省都落英文）。"""
    key = (lang or "").strip().lower()
    if key.startswith("zh"):
        return dict(SAVING_TEXTS["zh"])
    if key.startswith("ar"):
        return dict(SAVING_TEXTS["ar"])
    return dict(SAVING_TEXTS["en"])



def _card_texts(nodes) -> list[str]:
    out = []
    for n in nodes:
        for value in (n.text, n.desc):
            value = (value or "").strip()
            if value:
                out.append(value)
    return out


def match_card(nodes, hints_zh, hints_en, hints_ar) -> str | None:
    """在控件树里按三种语言的文案找卡片，返回命中的那一条文本。"""
    for text in _card_texts(nodes):
        low = text.lower()
        for hint in hints_zh:
            if hint in text:
                return text
        for hint in hints_en:
            if hint in low:
                return text
        for hint in hints_ar:
            if hint in text:
                return text
    return None


def card_dispatched(dev: Device, titles) -> str | None:
    """卡片不一定在桌面第一屏（智慧建议是轮播），退一步查 logcat 是否已渲染。

    `TpkServiceCardProvider ... cardInfo: CardInfo(...businessData={"data":{"tvTitle":"省电建议"...`
    这一行同时带着卡片标题，是「已经生成出这张卡」最直接的证据。

    **titles 要传多语言**：卡片标题会跟随系统语言（英语 `Save Power` /
    阿拉伯语 `توفير الطاقة`），只比中文会漏判。
    """
    if isinstance(titles, str):
        titles = (titles,)
    out = dev.shell("logcat -d -s TpkServiceCardProvider:D TACS-DynamicManager:D")
    if not out.strip():
        return None
    wanted = [t.lower() for t in titles if t]
    for line in out.splitlines():
        if "tvTitle" not in line:
            continue
        low = line.lower()
        if any(t in low for t in wanted):
            return line.strip()[:180]
    return None


def open_debug_page(dev: Device, r: Runner) -> None:
    """先设好时间再 force-stop + start，让 KPLC 日期框默认成目标日。

    开跑前必须先唤醒 + 解锁：`am start` 在锁屏/通知栏状态下会把界面推到
    NotificationShade 后面，`wait_focus("atomicbrain")` 直接超时（实测）。
    """
    r.step("重启 TransAtomicBrain 调试页（让 KPLC 日期默认成今天）")
    # 锁屏 / 亮着通知栏时 am start 起不来，先唤醒解锁
    if not dev.screen_on():
        dev.key(KEY_WAKEUP)
        _wait_screen_on(dev, True, timeout=4.0)
    if dev.locked():
        _unlock_with_retries(dev, r, 3)
        time.sleep(0.6)
    dev.shell(f"am force-stop {ATOMIC_PACKAGE}")
    time.sleep(1.6)
    out = dev.shell(f"am start -n {ATOMIC_ACTIVITY}")
    if "Error" in out or "Exception" in out:
        raise UiError(f"启动 {ATOMIC_ACTIVITY} 失败：{out.strip()[:300]}")
    try:
        dev.wait_focus("atomicbrain", timeout=20.0)
    except UiError:
        # 偶尔焦点还留在 launcher / 通知栏，再解锁一次重试
        r.log(f"启动后焦点还在 {dev.focus()!r}，解锁后重试一次")
        _unlock_with_retries(dev, r, 3)
        dev.shell(f"am start -n {ATOMIC_ACTIVITY}")
        dev.wait_focus("atomicbrain", timeout=15.0)
    time.sleep(1.2)
    r.ok(dev.focus())


def scroll_to_kplc(dev: Device, r: Runner, max_rounds: int = 10) -> None:
    """滚到底部的 KPLC 停电卡片 debug 区，直到查询按钮出现在屏内。"""
    r.step("滚到调试页底部的「KPLC 停电卡片 debug」区域")
    w, h = dev.screen_size()
    for i in range(1, max_rounds + 1):
        btn = dev.find_opt(rid=RID_KPLC_QUERY)
        if btn is not None and 0 < btn.center[1] < h - 40:
            r.ok(f"已滚到 KPLC 区（第 {i} 次后按钮在 {btn.center}）")
            return
        dev.swipe(w // 2, int(h * 0.82), w // 2, int(h * 0.30), 260)
        time.sleep(0.45)
    raise UiError("滑了 10 次仍没看到「查询 KPLC API」按钮，调试页结构可能变了。")


def check_kplc_fields(dev: Device, r: Runner, target: _dt.date) -> None:
    """确认区域/日期已经是期望值（日期靠「先设系统时间」自然带出来）。"""
    r.step("确认 KPLC 调试区的区域与日期")
    area = dev.find_opt(rid=RID_KPLC_AREA)
    date_node = dev.find_opt(rid=RID_KPLC_DATE)
    area_text = (area.text if area else "").strip()
    date_text = (date_node.text if date_node else "").strip()
    r.log(f"区域={area_text!r} 日期={date_text!r}")
    if area_text.upper() != KPLC_AREA.upper():
        raise UiError(
            f"KPLC 区域是 {area_text!r}，期望 {KPLC_AREA!r}。"
            "这个输入框在有键盘时会滚出屏幕、坐标点击不可靠，"
            "请手动确认调试页里 area 是 MATASIA 后重试。")
    if date_text != target.isoformat():
        raise UiError(
            f"KPLC 日期是 {date_text!r}，期望 {target.isoformat()!r}。"
            "日期框的默认值取「设备当天」，所以必须**先设系统时间再重启 App**；"
            f"当前设备时间 {dev.shell('date').strip()}")
    r.ok(f"区域 {KPLC_AREA} / 日期 {date_text}")


def mock_battery(dev: Device, r: Runner, level: int = MOCK_LEVEL) -> None:
    """把电池 mock 成指定电量 + 放电中，再点调试页的「Mock 电量=30」。

    两步都要做：`dumpsys battery set` 改的是系统 BatteryManager 的读数（规则 31/51
    读的就是它），调试页的按钮额外注入一条 BATTERY_LEVEL 事件推原子化立刻重算。
    """
    r.step(f"把电量 mock 成 {level}% 且处于放电中")
    dev.shell(f"dumpsys battery set level {level}")
    dev.shell("dumpsys battery set status 1")          # 1 = DISCHARGING
    # set status 1 不一定能把 usb powered 关掉，一起改成 false 才会让规则 51 成立
    dev.shell("dumpsys battery unplug")
    time.sleep(0.8)
    raw = dev.shell("dumpsys battery")
    level_now = re.search(r"level:\s*(\d+)", raw)
    status_now = re.search(r"status:\s*(\d+)", raw)
    r.log(f"dumpsys battery → level={level_now.group(1) if level_now else '?'} "
          f"status={status_now.group(1) if status_now else '?'}")
    if not level_now or int(level_now.group(1)) != level:
        raise UiError(f"电量没 mock 成功，当前 {level_now.group(1) if level_now else '未知'}%")

    r.step(f"点调试页的「Mock 电量={level}」按钮")
    btn = dev.wait_node(rid=RID_MOCK_BATTERY, timeout=10.0)
    dev.tap_node(btn, 0.8)
    time.sleep(2.0)
    log_node = dev.find_opt(rid=RID_KPLC_LOG)
    tail = (log_node.text if log_node else "") or ""
    if "Mock BATTERY_LEVEL" in tail:
        r.ok("调试页已确认注入 BATTERY_LEVEL")
    else:
        r.log(f"调试页日志里没看到 Mock BATTERY_LEVEL，继续（tail={tail[-160:]!r}）")


def reset_battery(dev: Device, r: Runner | None = None) -> None:
    """还原电池读数 —— 不还原会污染后续所有跟电量相关的卡片。"""
    try:
        dev.shell("dumpsys battery reset")
        time.sleep(0.5)
        raw = dev.shell("dumpsys battery")
        level_now = re.search(r"level:\s*(\d+)", raw)
        if r:
            r.log(f"已还原电池读数（level={level_now.group(1) if level_now else '?'}）")
    except Exception as exc:                       # 收尾失败不影响结果
        if r:
            r.log(f"还原电池读数时出错（不影响卡片）：{exc}")


def _kplc_text(dev: Device, rid: str) -> str:
    """读调试页某个 TextView 的文本（结果框 / 日志框）。"""
    node = dev.find_opt(rid=rid)
    return ((node.text if node else "") or "").strip()


def _kplc_records(text: str) -> int | None:
    """从结果框文本里解析「共 N 条记录」的 N；没有这个形态返回 None。

    真机实测（X6765 / atomicbrain 17.11.00.104）结果框只有三种形态：
      * 成功：`共 1 条记录:\n\n[0] id=376  date=2026-09-18T00:00:00.000+00:00 ...`
      * 零条：`未查询到停电记录 (area=MATASIA, date=2026-09-18)`
      * 失败：`查询异常: Chain validation failed`
    所以「查询成功但 0 条」必须算失败 —— 否则后面只会白等 90 秒，
    报出来的错是「没看到卡片」，根本看不出是公告压根没查到。
    """
    m = KPLC_OK_RE.search(text or "")
    return int(m.group(1)) if m else None


def query_kplc(dev: Device, r: Runner, target: _dt.date,
               rounds: int = KPLC_QUERY_ROUNDS) -> str:
    """点「查询 KPLC API」，直到结果框出现「共 N 条记录」且 N>=1。

    失败不立刻抛：证书校验（设备时间太靠前时 Chain validation failed）、
    网络抖动、查询还没回来，都会在真机上偶发。每轮隔 KPLC_RETRY_GAP_SEC 秒
    重按一次按钮，最多 rounds 轮；全部失败才抛，且把最后一次的结果框和
    日志尾部一起带出来，让人一眼看出是「没公告」还是「查询报错」。
    """
    last_result = ""
    last_log = ""
    for attempt in range(1, rounds + 1):
        r.step(f"点「查询 KPLC API」（第 {attempt}/{rounds} 轮）")
        btn = dev.wait_node(rid=RID_KPLC_QUERY, timeout=10.0)
        dev.tap_node(btn, 0.6)

        deadline = time.time() + KPLC_QUERY_WAIT_SEC
        while time.time() < deadline:
            time.sleep(1.5)
            last_result = _kplc_text(dev, RID_KPLC_RESULT)
            last_log = _kplc_text(dev, RID_KPLC_LOG)
            if not last_result:
                continue
            count = _kplc_records(last_result)
            if count is not None and count >= 1:
                r.ok(f"KPLC 查询成功：{KPLC_AREA} / {target.isoformat()} 共 {count} 条记录")
                r.log(last_result[:400].replace("\n", " | "))
                return last_result
            tail = last_log.splitlines()[-3:] if last_log else []
            r.log(f"第 {attempt} 轮还没拿到公告：结果={last_result[:160]!r} "
                  f"日志尾={tail}")

        if attempt < rounds:
            gap = KPLC_RETRY_GAP_SEC
            r.log(f"第 {attempt} 轮未成功，等 {gap:.0f} 秒后重查")
            for _ in range(int(gap)):
                r.check()
                time.sleep(1.0)

    hint = ""
    if any(marker in (last_result or "") for marker in KPLC_FAIL_MARKERS):
        hint = ("结果框里是失败/零条的提示。若是 `Chain validation failed`，"
                "说明查询时设备时间太靠前导致 HTTPS 证书校验失败 —— 先用"
                "当前真实日期查一次、再把日期框改回目标日重查。"
                "若是「未查询到停电记录」，说明该 area/date 当天真的没有公告，"
                "换一个有公告的日期或地区。")
    raise UiError(
        f"点了 {rounds} 轮「查询 KPLC API」，{KPLC_AREA} / {target.isoformat()} "
        f"始终没查到停电公告。最后结果：{last_result[:300]!r}；"
        f"日志尾：{(last_log.splitlines()[-3:] if last_log else [])}. {hint}")


def _prepare_kplc_date_field(dev: Device, r: Runner, target: _dt.date) -> None:
    """把调试页的「日期」框弄成目标日，同时保证设备时钟能让 HTTPS 证书通过。

    这两个要求是冲突的，实测（X6765，2026-12-10）：
      * 日期框**只在 App 启动时取一次**「设备当天」，之后改系统时间它不会跟着变；
      * KPLC 接口的证书校验读的是**设备当前时钟**，把时钟拨到 2026-09-18 再查
        会稳定报 `查询异常: Chain validation failed`（因为证书校验发生在当前真实
        时间轴上，2026-09 早已过期/未生效）。
    用「启动时日期框取目标日 → 再把时钟拨回真实时间」就同时满足：
      open_debug_page 前系统时间 = target 12:29  →  日期框 = target
      查询前系统时间 = 现在真实时间              →  证书校验通过
    实测这样能稳定查到 2026-09-18 的那 1 条 MATASIA 公告。
    """
    r.step("确认查询前设备时钟能通过 HTTPS 证书校验")
    now = _dt.datetime.now(_dt.timezone.utc).astimezone(
        _dt.timezone(_dt.timedelta(hours=3)))
    set_system_datetime(dev, r, now.date(), now.hour, now.minute)
    r.ok(f"设备时钟已拨到真实时间 {dev.shell('date').strip()}")
    # 日期框此时仍是启动时取的 target，核对一下（不满足就明确报错，别静默走下去）
    date_text = _kplc_text(dev, RID_KPLC_DATE)
    if date_text and date_text != target.isoformat():
        raise UiError(
            f"日期框是 {date_text!r}，期望 {target.isoformat()!r}。"
            "日期框只在 App 启动时取一次设备当天，所以必须先设系统时间再重启调试页。")


def query_kplc_with_valid_clock(dev: Device, r: Runner, target: _dt.date) -> str:
    """查询时把设备时钟拨到真实时间（过 HTTPS 证书校验），查完恢复目标测试日。

    日期框在 App 启动时就定死了（= 启动时的设备当天 = target），拨时钟不会改它，
    所以「日期查 target、证书用真实时间」可以同时成立。
    """
    _prepare_kplc_date_field(dev, r, target)
    try:
        return query_kplc(dev, r, target)
    finally:
        set_system_datetime(dev, r, target, SETUP_HOUR, SETUP_MIN)


def screen_off_and_unlock(dev: Device, r: Runner, off_sec: int,
                          unlock_retries: int = 3) -> tuple[str, str]:
    """息屏 off_sec 秒再亮屏上滑解锁 —— 规则 33（时段触发）就靠这次亮屏唤醒。"""
    r.step(f"息屏 {off_sec} 秒再亮屏上滑解锁")
    dev.shell("input keyevent 111")                # 收键盘
    time.sleep(0.4)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    dev.stayon(False)
    dev.key(223)                                   # KEYCODE_SLEEP
    _wait_screen_on(dev, False, timeout=4.0)
    off_at = dev.shell("date '+%H:%M:%S'").strip()
    r.log(f"已息屏，当前 {off_at}")
    left = max(0, int(off_sec))
    while left > 0:
        r.check()
        step = min(5, left)
        r.tick(left)
        time.sleep(step)
        left -= step
    dev.shell("logcat -c")                         # 别被上一轮的派发日志骗到
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=5.0)
    dev.stayon(True)
    time.sleep(1.2)
    _unlock_with_retries(dev, r, unlock_retries)
    ensure_home_before_confirm(dev, r)
    wake_at = dev.shell("date '+%H:%M:%S'").strip()
    r.shot("解锁后桌面")
    return off_at, wake_at


def wait_card(dev: Device, r: Runner, wait_sec: int,
              hints_zh, hints_en, hints_ar, title: str) -> str | None:
    """解锁后等卡片；控件树看不到就退一步查 logcat 里是否已渲染。

    智慧建议是轮播的，卡片不一定在第一屏 —— 英语/阿拉伯语下经常被别的卡占位，
    这时 logcat 里 `TpkServiceCardProvider ... tvTitle=...` 才是最可靠的证据。
    """
    r.step(f"等待{title}出现")
    start = time.time()
    while time.time() - start < wait_sec:
        r.check()
        elapsed = int(time.time() - start)
        try:
            nodes = dev.dump()
        except UiError:
            time.sleep(2.0)
            continue
        found = match_card(nodes, hints_zh, hints_en, hints_ar)
        if found:
            r.log(f"第 {elapsed} 秒在桌面命中：「{found}」，控件 {len(nodes)} 个")
            r.shot(title)
            return found
        if elapsed >= 5:
            dispatched = card_dispatched(dev, (*hints_zh, *hints_en, *hints_ar))
            if dispatched:
                r.log(f"第 {elapsed} 秒卡片已渲染（不在第一屏）：{dispatched}")
                r.shot(title)
                return "已派发到智慧建议轮播（未在第一屏）"
        if elapsed and elapsed % 10 == 0:
            r.log(f"第 {elapsed} 秒还没有{title}（控件 {len(nodes)} 个）")
        time.sleep(2.0)
    r.shot(f"{title}（超时）")
    return None


def _set_network(dev: Device, r: Runner, on: bool) -> None:
    r"""开关 wifi + 数据。

    atomicbrain 一启动就会异步拉 KPLC 公告（实测 50~60 秒），把注入的缓存
    覆盖成真实公告；真实公告的 county 全是 "PARTS OF XXX COUNTY"，
    省电/恢复卡要求 STRONG（county 等于 KE-\d+），覆盖后必不出卡。
    所以注入前后必须断网，跑完再开回来。
    """
    cmd = "enable" if on else "disable"
    r.step(f"{'恢复' if on else '断开'}网络（svc wifi/data {cmd}）")
    dev.shell(f"svc wifi {cmd}")
    dev.shell(f"svc data {cmd}")
    time.sleep(1.0 if not on else 2.5)
    r.ok(f"网络已{'恢复' if on else '断开'}")


def inject_battery(dev: Device, r: Runner, *, level: int, charging: bool = False) -> None:
    """走 DebugService 的 query 通道注入电量/充电状态。

    ``dumpsys battery set`` 对 atomicbrain **无效** —— 它读的是自己
    DataProvider 的缓存（真实 BatteryService 广播），只有这条 query 通道
    （`action_type=query` + `data_type=BATTERY_LEVEL`）才会覆盖。
    """
    pairs = [("BATTERY_LEVEL", {"level": int(level)}),
             ("BATTERY_CHARGER", {"charging": bool(charging)})]
    for dtype, payload in pairs:
        blob = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
        extras = [
            "--es", "action_type", "query",
            "--es", "data_type", dtype,
            "--es", "json_data", blob,
            "--ez", "json_b64", "true",
        ]
        r.step(f"注入 {dtype} = {json.dumps(payload, ensure_ascii=False)}")
        out, component = card_inject.dispatch_command(dev, extras, r)
        if not card_inject.dispatch_ok(out):
            raise UiError(
                f"注入 {dtype} 失败（通道 {component}）：{out.strip()[:300]}。"
                "这条通道是 DemoHost 的 RuleMockService，缺它就没法给 atomicbrain "
                "喂测试电量。")
        r.ok(f"已投递到 {component}")
        time.sleep(1.2)


def verify_battery_injection(dev: Device, r: Runner) -> None:
    """看 logcat 里 provider 有没有真的吃到注入值（排查用，失败不抛）。"""
    tail = dev.shell(
        "logcat -d -t 400 | grep -E 'setTestData|setTestQueryData|enableTestMode' | tail -6"
    ).strip()
    if tail:
        r.log("电量注入回执：" + tail.replace("\n", " | ")[:400])
    else:
        r.log("没抓到电量注入回执（可能日志已滚掉），继续")


def diagnose_rule_support(dev: Device, r: Runner, rule_ids=("64380", "64381")) -> str:
    """把 atomicbrain 对这两条规则的「跳过」证据抓出来（排查用，不影响主流程）。

    这条日志的形态是 `isRuleSkip:ruleId=64380 key= value=1`：ruleId 不在
    `aitips/b;->f()` 的 sparse-switch 表里时 key 为空串，函数直接按
    `return true` 处理，于是规则在 parseRule 阶段就被跳过 —— 能力评估（日志里
    那些 `isRuleMatch AND match:sb=...`）只是 TimeSlotEvent 的另一条批量路径，
    意图/发送阶段永远不会执行。
    """
    pattern = "|".join(rule_ids)
    tail = dev.shell(
        f"logcat -d -t 3000 | grep -E 'isRuleSkip:ruleId=({pattern})|"
        f"parseRuleEntity:sendIntent ruleId=({pattern})' | tail -8"
    ).strip()
    if not tail:
        r.log("logcat 里暂时没有这两条规则的 isRuleSkip 记录（可能还没到评估点）")
        return ""
    r.log("规则跳过证据：" + tail.replace("\n", " | ")[:500])
    skipped = [rid for rid in rule_ids if f"isRuleSkip:ruleId={rid} key= value=1" in tail]
    if skipped:
        r.log(
            "⚠ 规则 " + "/".join(skipped) + " 被 isRuleSkip 判为 skip（key 为空）——"
            "当前 atomicbrain 版本上这两条规则的意图阶段不会执行，"
            "写缓存/注入电量都绕不过去。详见 docs/README 的停电卡章节。")
    return tail


def write_outage_cache(dev: Device, r: Runner, target: _dt.date, *,
                       start_local: tuple[int, int], end_local: tuple[int, int],
                       notice_id: int = 99001) -> dict:
    r"""写一条「county=KE-30」的停电公告进 brain_SP，供 64380/64381 真实评估。

    真实 KPLC 公告的 county 只有 ""/"PARTS OF XXX COUNTY"，而这两张卡的
    `blackout/d;->a()` 只有在关键词是 KE-\d+ 且**等于 county/region** 时才判
    STRONG（预警卡 64379 只要求 WEAK，所以它用真实公告就能出）。这里写一条
    数据形状正确的公告，让规则引擎自己算出 STRONG —— 走的仍然是真实的
    RuleManager → IntentFactory → TACS 渲染链路，不是 MockIntentEvent 直投。
    """
    item = brain_mmkv.outage_item(
        notice_id=notice_id,
        county="KE-30",
        region="NAIROBI REGION",
        area="PART OF WESTLANDS",
        day=target,
        start=_utc_iso(target, *start_local),
        end=_utc_iso(target, *end_local),
        title="Power Maintenance Notice",
    )
    brain_mmkv.write_kplc_cache(dev, r, day=target, items=[item],
                               county_code="KE-30", county_name="Nairobi")
    return item


def _utc_iso(target: _dt.date, hour: int, minute: int) -> str:
    """设备时区是 Africa/Nairobi(EAT=UTC+3)，把本地时刻换算成带 +00:00 的 ISO。"""
    local = _dt.datetime.combine(target, _dt.time(int(hour), int(minute)))
    utc = local - _dt.timedelta(hours=3)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.000+00:00")


def _run_mock(dev: Device, r: Runner, *, lang: str, wait_sec: int) -> dict:
    """主路：直接把这套卡的 `index_v2.json` 页投给 TACS。

    与 KPLC / 电量 / 时区全都无关 —— 这条路上唯一可能失败的是
    `am start-service` 本身（宿主没有 MOCK 入口），以及小部件被别的
    高优先级卡占满。走哪条通道由 `card_inject.resolve_channel` 挑。
    """
    r.step(f"清掉原子化缓存（当前语言 {lang}）")
    card_inject.clear_atomic(dev, r)

    r.step("直投停电省电建议卡片（MockIntentEvent → TACS / TPK 64379 的 index_v2 页）")
    out = card_inject.inject(dev, r, card_inject.INTENT_OUTAGE, saving_texts(lang),
                             tag="saving", page_id=PAGE_SAVING)
    if not card_inject.dispatch_ok(out):
        raise UiError(card_inject.dispatch_error(out))
    r.ok("已投递 intent")

    found, kw, box = card_inject.wait_card(
        dev, r, card_inject.INTENT_OUTAGE,
        (*SAVING_HINTS_ZH, *SAVING_HINTS_EN, *SAVING_HINTS_AR),
        wait_sec=min(int(wait_sec), 60), shot_tag="停电省电建议卡片")
    if found is None or box is None:
        raise UiError(
            "直投的 intent 被接住了，但桌面上没滑出省电建议卡片。"
            "常见原因：①小部件被别的高优先级卡占满（先 pm clear launcher3 + "
            "atomicbrain 再来）；②当前语言不在中/英/阿三语里，文案对不上；"
            "③TPK 64379 没在运行时注册表里（pm clear com.transsion.atomiccore 重建一次）。")
    return {
        "card_text": found,
        "card_keyword": kw or "",
        "card_box": box,
        "lang": lang,
        "path": "mock",
        "dispatch": out,
    }


def run(dev: Device | None = None, emit=None, *,
        year: int = DEFAULT_YEAR, month: int = DEFAULT_MONTH, day: int = DEFAULT_DAY,
        hour: int = TRIGGER_HOUR, minute: int = TRIGGER_MIN,
        off_sec: int = OFF_SECONDS, wait_sec: int = WAIT_CARD_SEC,
        battery: int = MOCK_LEVEL, unlock_retries: int = 3, mode: str = "real",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    mode = (mode or "real").strip().lower()
    if mode not in ("auto", "mock", "real"):
        raise UiError(f"mode 只能是 real / mock，收到 {mode!r}")
    if mode == "auto":
        # 旧版 auto 会先直投、失败才走真实链路；直投出来的卡和真实链路一模一样，
        # 看日志也分不出到底验证了哪条路。现在一律按 real 处理。
        r.log("mode=auto 已废弃：不再先直投，按 real（只走真实链路）处理")
        mode = "real"

    if not (10 <= off_sec <= 300):
        raise UiError("off_sec（息屏等待）必须在 10~300 秒之间")
    if not (20 <= wait_sec <= 240):
        raise UiError("wait_sec（等卡片）必须在 20~240 秒之间")
    if not (1 <= battery <= 100):
        raise UiError("battery（mock 电量）必须在 1~100 之间")
    if not (0 <= hour <= 23):
        raise UiError("触发小时必须在 0~23 之间")

    try:
        target = _dt.date(int(year), int(month), int(day))
    except ValueError as exc:
        raise UiError(f"触发日期不合法：{year}-{month}-{day}（{exc}）") from exc

    result = {
        "target_date": target.isoformat(),
        "trigger_at": f"{int(hour):02d}:{int(minute):02d}",
        "setup_at": f"{SETUP_HOUR:02d}:{SETUP_MIN:02d}",
        "kplc_area": KPLC_AREA,
        "battery": int(battery),
        "off_sec": int(off_sec),
        "wait_sec": int(wait_sec),
        "timezone": TIMEZONE,
        "country": COUNTRY,
    }

    # ── 直投（只有显式选 mock 才走；真实链路不会再降级到这里）──
    if mode == "mock":
        lang = card_inject.device_lang(dev)
        mock = _run_mock(dev, r, lang=lang, wait_sec=int(wait_sec))
        result.update({
            "path": "mock",
            "lang": lang,
            "card_text": mock["card_text"],
            "card_box": mock["card_box"],
            "steps": r._no,
            "ok": True,
        })
        dev.stayon(False)
        result["device_time_after"] = dev.shell(
            "date '+%Y-%m-%d %H:%M:%S %Z'").strip()
        result["summary"] = (
            f"完成（直投）。把 TPK 64379 的 index_v2 页直接投给 TACS，"
            f"绕开 KPLC 公告 / root / 时区 / 电量 mock 四重依赖，"
            f"桌面出现停电省电建议卡片：{mock['card_text']}。")
        return result

    # ── 真实链路（root + KPLC 公告 + 时区 + 电量 mock + 息屏解锁）──
    # 这里不再有「直投失败就退回」的兜底，也不再有「没 root 就直投」。
    ensure_installed(dev, r, apk_path=OUTAGE_DEBUG_APK,
                     version_code=OUTAGE_DEBUG_VERSION)
    _ensure_network(dev, r)
    # 时区/国家是设备级开关，_set_timezone 会把整机搬到内罗毕；跑前记一份，
    # 下面 finally 里写回（main.py 的 finally 还会再兜一次，幂等）。
    ensure_region_snapshot(dev)
    _set_timezone(dev, r)

    # 先解锁回桌面，否则 pm clear 之后的第一次解锁会被这次用掉
    r.step("先解锁回桌面")
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    time.sleep(0.8)
    if dev.locked():
        _unlock_with_retries(dev, r, unlock_retries)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    r.ok("已在桌面")

    # 日期框默认取「设备当天」，所以时间必须比 App 启动更早设好
    r.step(f"把系统时间调到 {target.isoformat()} "
           f"{SETUP_HOUR:02d}:{SETUP_MIN:02d}（比触发时间早一分钟）")
    set_system_datetime(dev, r, target, SETUP_HOUR, SETUP_MIN)
    r.ok(f"设备时间 {dev.shell('date').strip()}")

    _clear_atomic(dev, r)

    hit = None
    network_off = False
    try:
        open_debug_page(dev, r)
        scroll_to_kplc(dev, r)
        check_kplc_fields(dev, r, target)
        _inject_county(dev, r, target)
        mock_battery(dev, r, int(battery))
        result["kplc_result"] = query_kplc_with_valid_clock(dev, r, target)
        _set_network(dev, r, False)
        network_off = True
        r.step(f"写入规则可匹配的 KE-30 停电缓存（{target.isoformat()} 09:00-21:00）")
        write_outage_cache(dev, r, target, start_local=(9, 0), end_local=(21, 0))
        inject_battery(dev, r, level=int(battery), charging=False)
        verify_battery_injection(dev, r)

        r.step(f"把系统时间调到 {target.isoformat()} {int(hour):02d}:{int(minute):02d}")
        set_system_datetime(dev, r, target, int(hour), int(minute))
        r.ok(f"设备时间 {dev.shell('date').strip()}")

        time.sleep(2.0)
        result["rule_diag"] = diagnose_rule_support(dev, r)

        off_at, wake_at = screen_off_and_unlock(dev, r, int(off_sec), unlock_retries)
        result["screen_off_at"] = off_at
        result["screen_on_at"] = wake_at

        hit = wait_card(dev, r, int(wait_sec),
                        SAVING_HINTS_ZH, SAVING_HINTS_EN, SAVING_HINTS_AR,
                        "停电省电建议卡片")
        result["card_text"] = hit

        # 确认卡片在还原电池之前 —— reset_battery 会让卡片立刻消失
        r.step("确认智慧建议卡片")
        ensure_home_before_confirm(dev, r)
        # 曾经写的是 `ok = bool(hit) or r.confirm()`，但那会在命令行直跑时
        # 造出**假成功**：没有 confirm_fn 时 `Runner.confirm()` 恒返回 True
        # （见 scenario_birthday.Runner.confirm 的第一个分支），于是
        # `card_text=None`（wait_card 既没在控件树命中、logcat 里也没有
        # tvTitle 渲染记录）照样判 ok=True。假成功比诚实失败更糟 ——
        # 前端显示「已触发」，人再去桌面找却什么都没有。
        # 现在：命中就直接成功；没命中只在**真有确认回调**时多给一次机会
        # （_confirm_impl 会再滑一轮轮播 + 入库，是真正的二次识别）。
        if hit:
            ok = True
        elif r.confirm_fn is not None:
            ok = bool(r.confirm())
        else:
            ok = False
        if not ok:
            raise UiError(
                f"解锁后等了 {int(wait_sec)} 秒，既没在桌面看到省电建议卡片，"
                "日志里也没有 tvTitle=省电建议 的渲染记录。"
                "常见原因：①电量没低于 49% 或设备被判定在充电（规则 51/31）——"
                "看上面那条「电量注入回执」里有没有 setTestData；"
                f"②注入的公告没被规则引擎读到（{target.isoformat()} 09:00-21:00 EAT，"
                "county=KE-30）；"
                "③当天停电卡额度已被预警卡用掉（三张卡同属 conflict_group"
                " kplc_power_outage_active）；"
                "④当前 atomicbrain 版本把 64380 判成 isRuleSkip（见上面「规则跳过证据」），"
                "这种情况在应用层绕不过去。")
        r.ok(f"已确认停电省电建议卡片：{hit or '人工确认'}")
    finally:
        if network_off:
            _set_network(dev, r, True)
        reset_battery(dev, r)
        # 时区/国家同理：残留成 KE/Africa/Nairobi 会让 8 张 festival_* 在前端
        # 被置灰，且界面看不出是上一张卡留下的。restore 内部自带 try/except，
        # 收尾绝不抛异常（把已成功的卡判失败比留脏数据更糟）。
        restore_region_after_run(dev, r, result)

    dev.stayon(False)
    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。时区 {TIMEZONE}、国家 {COUNTRY}；"
        f"在 atomicbrain 调试页（{OUTAGE_DEBUG_VERSION}）把 KPLC 区域设成 {KPLC_AREA}、"
        f"查到 {target.isoformat()} 的真实停电公告（{(result.get('kplc_result') or '')[:80]}），"
        f"再用「Mock 电量=30」把电量注入成 {int(battery)}% / 放电中，时间设到 "
        f"{target.isoformat()} {int(hour):02d}:{int(minute):02d}，"
        f"息屏 {int(off_sec)} 秒再亮屏上滑解锁，桌面出现停电省电建议卡片。"
        "（未走 MockIntentEvent 直投）")
    return result


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="停电省电建议卡片")
    ap.add_argument("off_sec", nargs="?", type=int, default=OFF_SECONDS)
    ap.add_argument("wait_sec", nargs="?", type=int, default=WAIT_CARD_SEC)
    ap.add_argument("--mode", default="real", choices=("auto", "mock", "real"),
                    help="real=只走真实链路（默认）；mock=只直投（渲染验证用）")
    ap.add_argument("--serial", default="", help="接了两台机器时必填")
    ns = ap.parse_args()
    try:
        _dev = Device(serial=ns.serial) if ns.serial else None
        out = run(dev=_dev, emit=_cli_emit, off_sec=ns.off_sec,
                  wait_sec=ns.wait_sec, mode=ns.mode)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)

