"""停电恢复卡片（KPLC Power Outage Restoration）触发场景。

对应 atomicbrain 规则 **64381**（`AITIPS_Power_outage_restoration`，intent 同预警卡）：

  33  TimeSlotAbility        时段触发（0 = 到点触发）
  29  CountryAbility         国家必须 CONTAIN "KE"
  21  MinTimeIntervalAbility 两张恢复卡之间至少 60 分钟（extra.type = MIN）

**与省电卡的关键差别**：
- 不需要 mock 电量（规则 64381 根本不检查电量和充电状态）；
- 时间调到停电公告结束前 2 小时（16:30），而不是停电进行中的 12:30；
- **必须先 `dumpsys battery reset`**：三张停电卡同属 `conflict_group:
  kplc_power_outage_active`，先到的会把后来的 DROP 掉。上一轮省电卡留下的
  `dumpsys battery set level 30` 是持久的，不清就会让省电卡一直先出，
  日志里能看到 `TAB.BlackoutIntent: sendIntent: blocked by conflict_group,
  scenario=RESTORATION`。

流程（用户 m08836 指定：在省电卡基础上去掉电量 mock、时间改 16:30）：
  保网络 → 装 TransAtomicBrain → 时区内罗毕 + 国家 KE → 清掉电池 mock →
  系统时间 09-18 12:29 → pm clear atomiccore + atomicbrain → 打开 debug 页滚到底 →
  点「查询 KPLC API」→ 时间调到 16:30 → 息屏 10 秒 → 亮屏上滑解锁 → 出卡
"""
from __future__ import annotations

import datetime as _dt
import time

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

import card_inject
from scenario_atomic_mock import ensure_installed
from scenario_birthday import (
    Runner,
    _cli_emit,
    _unlock_with_retries,
    ensure_home_before_confirm,
    set_system_datetime,
)
from scenario_power_outage import (
    COUNTRY,
    TIMEZONE,
    _clear_atomic,
    _ensure_network,
    _inject_county,
    _set_timezone,
    ensure_region_snapshot,
    restore_region_after_run,
)
from scenario_power_saving import (
    DEFAULT_DAY,
    DEFAULT_MONTH,
    DEFAULT_YEAR,
    KPLC_AREA,
    OUTAGE_DEBUG_APK,
    OUTAGE_DEBUG_VERSION,
    PAGE_RESTORE,
    SETUP_HOUR,
    SETUP_MIN,
    _set_network,
    check_kplc_fields,
    diagnose_rule_support,
    reset_battery,
    open_debug_page,
    query_kplc,
    query_kplc_with_valid_clock,
    scroll_to_kplc,
    screen_off_and_unlock,
    wait_card,
    write_outage_cache,
)

# 恢复卡默认 16:30（= 公告 05:30~14:00 UTC 即 08:30~17:00 EAT 结束前 2 小时）
TRIGGER_HOUR = 16
TRIGGER_MIN = 30
OFF_SECONDS = 10
WAIT_CARD_SEC = 90

# 卡片文案（中/英/阿）—— 与省电卡区分开
RESTORE_HINTS_ZH = ("电力恢复时间", "恢复时间", "电力已恢复", "供电已恢复", "电力恢复")
RESTORE_HINTS_EN = ("power restoration", "power restored", "restoration time",
                    "electricity restored", "power is back", "restored")
RESTORE_HINTS_AR = ("استعادة الكهرباء", "عودة الكهرباء", "وقت الاستعادة",
                    "تم استعادة", "الكهرباء", "استعادة")

# ── 直投主路（mode=mock）──────────────────────────────────────────────
# 电力恢复是 TPK 64379 的 `pages/index_v3.json`（页里 tvTitle 默认就写
# 「电力恢复时间」），所以只要在载荷顶层带 `cardData.pageId` 就能跳过
# KPLC 公告 / root / 时区 / 息屏解锁，直接出卡。
RESTORE_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "电力恢复时间",
        "tvTimeRange": "17:00",
        "tvSubtitle": "请耐心等候",
        "tvSource": "基于KPLC官方渠道",
    },
    # 英文标题必须与 RESTORE_HINTS_EN 里的词对得上：`Power restored` 里的
    # "restored" 确实在 hints 里，但真机上被截断成 `Power restore…` 就命中不了，
    # 所以标题改成 hints 里最稳的 `Restoration` 短语。
    "en": {
        "tvTitle": "Power restoration",
        "tvTimeRange": "17:00",
        "tvSubtitle": "Please wait",
        "tvSource": "Based on KPLC",
    },
    "ar": {
        "tvTitle": "استعادة الكهرباء",
        "tvTimeRange": "17:00",
        "tvSubtitle": "يرجى الانتظار",
        "tvSource": "بناءً على KPLC",
    },
}


def restore_texts(lang: str) -> dict[str, str]:
    """按语言取直投用的渲染字段（大小写/缺省都落英文）。"""
    key = (lang or "").strip().lower()
    if key.startswith("zh"):
        return dict(RESTORE_TEXTS["zh"])
    if key.startswith("ar"):
        return dict(RESTORE_TEXTS["ar"])
    return dict(RESTORE_TEXTS["en"])


def _run_mock(dev: Device, r: Runner, *, lang: str, wait_sec: int) -> dict:
    """主路：直接把 `index_v3.json` 页投给 TACS。

    与 KPLC / 时区 / 电量 / 息屏解锁全都无关 —— 唯一可能失败的是
    `am start-service` 本身，以及小部件被别的高优先级卡占满。
    """
    r.step(f"清掉原子化缓存（当前语言 {lang}）")
    card_inject.clear_atomic(dev, r)

    r.step("直投停电恢复卡片（MockIntentEvent → TACS / TPK 64379 的 index_v3 页）")
    out = card_inject.inject(dev, r, card_inject.INTENT_OUTAGE, restore_texts(lang),
                             tag="restore", page_id=PAGE_RESTORE)
    if not card_inject.dispatch_ok(out):
        raise UiError(card_inject.dispatch_error(out))
    r.ok("已投递 intent")

    found, kw, box = card_inject.wait_card(
        dev, r, card_inject.INTENT_OUTAGE,
        (*RESTORE_HINTS_ZH, *RESTORE_HINTS_EN, *RESTORE_HINTS_AR),
        wait_sec=min(int(wait_sec), 60), shot_tag="停电恢复卡片")
    if found is None or box is None:
        raise UiError(
            "直投的 intent 被接住了，但桌面上没滑出电力恢复卡片。"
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
        unlock_retries: int = 3, mode: str = "real",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    mode = (mode or "real").strip().lower()
    if mode not in ("auto", "mock", "real"):
        raise UiError(f"mode 只能是 real / mock，收到 {mode!r}")
    if mode == "auto":
        r.log("mode=auto 已废弃：不再先直投，按 real（只走真实链路）处理")
        mode = "real"

    if not (10 <= off_sec <= 300):
        raise UiError("off_sec（息屏等待）必须在 10~300 秒之间")
    if not (20 <= wait_sec <= 240):
        raise UiError("wait_sec（等卡片）必须在 20~240 秒之间")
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
            f"完成（直投）。把 TPK 64379 的 index_v3 页直接投给 TACS，"
            f"绕开 KPLC 公告 / root / 时区 / 息屏解锁四重依赖，"
            f"桌面出现电力恢复时间卡片：{mock['card_text']}。")
        return result

    # ── 真实链路（不再有直投兜底）──
    ensure_installed(dev, r, apk_path=OUTAGE_DEBUG_APK,
                     version_code=OUTAGE_DEBUG_VERSION)
    _ensure_network(dev, r)
    # 时区/国家是设备级开关，_set_timezone 会把整机搬到内罗毕；跑前记一份，
    # 下面 finally 里写回（main.py 的 finally 还会再兜一次，幂等）。
    ensure_region_snapshot(dev)
    _set_timezone(dev, r)

    # 上一轮省电卡留下的 battery mock 是持久的，不清会让省电卡一直先出、
    # 恢复卡被 conflict_group 直接 DROP。
    r.step("清掉上一轮残留的电池 mock（否则省电卡会抢占 conflict_group）")
    reset_battery(dev, r)

    r.step("先解锁回桌面")
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    time.sleep(0.8)
    if dev.locked():
        _unlock_with_retries(dev, r, unlock_retries)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    r.ok("已在桌面")

    r.step(f"把系统时间调到 {target.isoformat()} "
           f"{SETUP_HOUR:02d}:{SETUP_MIN:02d}（让 KPLC 日期框默认成当天）")
    set_system_datetime(dev, r, target, SETUP_HOUR, SETUP_MIN)
    r.ok(f"设备时间 {dev.shell('date').strip()}")

    _inject_county(dev, r, target)
    _clear_atomic(dev, r)

    hit = None
    network_off = False
    try:
        open_debug_page(dev, r)
        scroll_to_kplc(dev, r)
        check_kplc_fields(dev, r, target)
        result["kplc_result"] = query_kplc_with_valid_clock(dev, r, target)
        dev.shell("dumpsys battery set status 2")

        r.step(f"把系统时间调到 {target.isoformat()} {int(hour):02d}:{int(minute):02d}"
               "（停电开始 2 小时后、结束前）")
        set_system_datetime(dev, r, target, int(hour), int(minute))
        r.ok(f"设备时间 {dev.shell('date').strip()}")

        time.sleep(2.0)
        result["rule_diag"] = diagnose_rule_support(dev, r)

        off_at, wake_at = screen_off_and_unlock(dev, r, int(off_sec), unlock_retries)
        result["screen_off_at"] = off_at
        result["screen_on_at"] = wake_at

        hit = wait_card(dev, r, int(wait_sec),
                        RESTORE_HINTS_ZH, RESTORE_HINTS_EN, RESTORE_HINTS_AR,
                        "停电恢复卡片")
        result["card_text"] = hit
    finally:
        if network_off:
            _set_network(dev, r, True)
        reset_battery(dev, r)
        # 时区/国家不还原会残留成 KE/Africa/Nairobi，之后 8 张 festival_* 在
        # 前端被置灰且看不出原因。restore 内部自带 try/except，绝不抛。
        restore_region_after_run(dev, r, result)

    r.step("确认智慧建议卡片")
    ensure_home_before_confirm(dev, r)
    # 与 scenario_power_saving 同一个坑：没有 confirm_fn 时 `Runner.confirm()`
    # 恒返回 True，`bool(hit) or r.confirm()` 会在没出卡时造假成功。
    # 只有真的拿到确认回调（前端一键运行那条路）才允许它兜底。
    if hit:
        ok = True
    elif r.confirm_fn is not None:
        ok = bool(r.confirm())
    else:
        ok = False
    if not ok:
        raise UiError(
            f"解锁后等了 {int(wait_sec)} 秒，既没在桌面看到电力恢复卡片，"
            "日志里也没有 tvTitle=电力恢复时间 的渲染记录。"
            "常见原因：①电量没清掉，省电卡抢了同一个 conflict_group（规则 51/31）；"
            f"②注入的公告没被规则引擎读到（{target.isoformat()} 09:00-21:00 EAT，"
            "county=KE-30）；"
            "③恢复卡要求落在「停电开始 2 小时后、结束之前」，时间点不对不会触发；"
            "④当前 atomicbrain 版本把 64381 判成 isRuleSkip（见上面「规则跳过证据」）。")
    r.ok(f"已确认停电恢复卡片：{hit or '自动识别确认'}")

    dev.stayon(False)
    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。时区 {TIMEZONE}、国家 {COUNTRY}；"
        f"KPLC 查询到 {target.isoformat()} 的停电公告，把时间设到 "
        f"{target.isoformat()} {int(hour):02d}:{int(minute):02d}"
        f"（停电开始 2 小时后、结束前），息屏 {int(off_sec)} 秒再亮屏上滑解锁，"
        "桌面出现电力恢复时间的卡片。（未走 MockIntentEvent 直投）")
    return result


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="停电恢复卡片")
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
