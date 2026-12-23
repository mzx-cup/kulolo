"""体验报告卡片：月度总结 / 年度总结。

触发方式：
  月度总结：系统时间调到满足规则的下一个周一 08:59，息屏 60 秒，上滑解锁，等待 1-2 分钟
  年度总结：系统时间调到下一个 12月25日 08:59，息屏 60 秒，上滑解锁，等待 1-2 分钟

一键运行内部会依次尝试多个合规日期。规则在不同周期有持久化的点击/最小间隔和
联网天数门槛，所以换一个仍满足星期/月日要求的后续日期，比原地重试或整体平移
设备日期更可靠；一轮没认到卡才切到下一候选，成功立即停止。
"""
from __future__ import annotations

import time
from datetime import date, timedelta

import app.cards.card_inject as card_inject
from app.devices.phone_ctl import Device, KEY_POWER, KEY_WAKEUP, UiError

from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    ensure_home_before_confirm,
    restart_brain,
    set_system_datetime,
)

# 月度 10053 的能力 17 要求首次联网时间距今超过 30 天。设备通常已经联网过，
# 所以给首个候选留 31 个日历日的余量（即使候选日 08:59 比当前时刻早若干小时，
# 也仍超过 30×24 小时）；不读取、也不修改设备里的联网时间戳。
MONTHLY_MIN_DAYS_AHEAD = 31
# 候选池的硬上限只防无限生成；真正的重试上限是下面的单次运行时间预算。
# 默认每次完整失败约 4~6 分钟，8 个候选足够覆盖典型持久频控/联网门槛余量。
MAX_DATE_ATTEMPTS = 8
# runner 在 40 分钟时强杀场景。给收尾与设备调用留 7 分钟，实际重试只用 33 分钟；
# 发起下一轮前还要预留「本轮观察等待 + 固定流程与确认余量」，避免下一轮跑到一半被强杀。
RETRY_TIME_BUDGET_SEC = 33 * 60
NEXT_ATTEMPT_RESERVE_SEC = 300
# 命中后 _confirm_impl 会异步截取实拍并裁切入库。这段流程结束前不能切通知栏/
# 回桌面，否则异步 dump 会撞上窗口动画和并发的 adb 操作，导致截图失败不入库。
HIT_ART_WAIT_SEC = 45.0


def _month_second_monday(year: int, month: int) -> date:
    """某月的第二个周一。"""
    first = date(year, month, 1)
    first_monday = first + timedelta(days=(7 - first.weekday()) % 7)
    return first_monday + timedelta(days=7)


def _next_month_second_monday(d: date) -> date:
    """计算「下个月的下个周一」：
    例：2026-11-04 → 下个月是 12月，12月第一个周一是 12月1日，下个周一就是 12月8日？
    不对，用户例子 11月4号 → 12月14号，说明是「下个月的第二个周一」：
    下个月第一天往后数，跳过第一个周一，取第二个周一。
    """
    year, month = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return _month_second_monday(year, month)


def _monthly_candidate_dates(now: date, limit: int = MAX_DATE_ATTEMPTS) -> list[date]:
    """从下个月起，依次给出满足周一 + 联网时长余量的「第二个周一」日期。"""
    out: list[date] = []
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    while len(out) < limit:
        candidate = _month_second_monday(year, month)
        if (candidate - now).days >= MONTHLY_MIN_DAYS_AHEAD:
            out.append(candidate)
        if len(out) < limit:
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def _yearly_candidate_dates(now: date, limit: int = MAX_DATE_ATTEMPTS) -> list[date]:
    """今年 12月25日还没过去就先用它，否则从明年起；之后逐年顺延。"""
    start_year = now.year if now <= date(now.year, 12, 25) else now.year + 1
    return [date(start_year + i, 12, 25) for i in range(limit)]


def _candidate_dates(report_type: str, now: date, limit: int = MAX_DATE_ATTEMPTS) -> list[date]:
    if report_type == "monthly":
        return _monthly_candidate_dates(now, limit)
    return _yearly_candidate_dates(now, limit)


def _fresh_runner(dev: Device, emit=None, *, control=None, confirm_fn=None, ask_fn=None) -> Runner:
    return Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)


def _can_start_another_attempt(elapsed_sec: float, wait_sec: int) -> bool:
    """在单次运行预算内，是否还够发起一轮完整尝试（含失卡识别的最坏余量）。"""
    need = max(0, int(wait_sec)) + NEXT_ATTEMPT_RESERVE_SEC
    return elapsed_sec + need <= RETRY_TIME_BUDGET_SEC


def _wait_hit_art(r: Runner, timeout: float = HIT_ART_WAIT_SEC) -> bool:
    """等本次命中的实拍/裁切/入库线程收尾；可被暂停/结束打断，不会无限等。"""
    worker = getattr(r, "_hit_art_thread", None)
    if worker is None:
        return True
    r.log("已命中卡片，等待实拍裁切并入库完成（期间不切换窗口）…")
    deadline = time.monotonic() + timeout
    while worker.is_alive() and time.monotonic() < deadline:
        r.check()
        worker.join(0.2)
    if worker.is_alive():
        r.log(f"警告：实拍入库等待 {timeout:g}s 后仍未结束，保留后台任务继续完成")
        return False
    r.log("卡片实拍/裁切/入库流程已结束")
    return True


def run(dev: Device | None = None, emit=None, *,
        report_type: str, wait_sec: int = 90,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = _fresh_runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    if report_type not in ("monthly", "yearly"):
        raise UiError(f"report_type 必须是 'monthly' 或 'yearly'，收到 {report_type!r}")
    if not (30 <= wait_sec <= 180):
        raise UiError("wait_sec 必须在 30~180 秒之间")

    result = {"report_type": report_type, "wait_sec": wait_sec, "attempts": []}
    _prepare(dev, r)

    now = device_date(dev)
    r.log(f"当前设备时间：{now}")

    candidates = _candidate_dates(report_type, now)
    label = "月度" if report_type == "monthly" else "年度"
    retry_started = time.monotonic()
    stopped_for_budget = False
    for attempt_no, target_date in enumerate(candidates, start=1):
        r.check()
        if attempt_no > 1:
            elapsed = time.monotonic() - retry_started
            if not _can_start_another_attempt(elapsed, wait_sec):
                stopped_for_budget = True
                r.log(f"本次已运行约 {elapsed:.0f}s，下一日期需预留 "
                      f"{wait_sec + NEXT_ATTEMPT_RESERVE_SEC}s；单次重试预算 "
                      f"{RETRY_TIME_BUDGET_SEC // 60} 分钟已不足，提前收尾，"
                      "避免被 40 分钟看门狗中途强杀")
                break
            r.log(f"上一候选日期没有确认到卡片，自动切换到下一个合规日期 "
                  f"{target_date}（第 {attempt_no}/{len(candidates)} 次尝试）")

        # 每轮都重启 brain 清空内存态窗口桶，防止上一轮拨时间留下的未来时间戳
        # 污染窗口桶（同 wake_alarm_delay 的根因）。持久化频控状态不受影响。
        restart_brain(dev, r)

        if report_type == "monthly":
            r.step(f"月度总结（第 {attempt_no}/{len(candidates)} 次）："
                   f"设置时间到合规的周一 {target_date} 08:59")
        else:
            r.step(f"年度总结（第 {attempt_no}/{len(candidates)} 次）："
                   f"设置时间到 12月25日 {target_date} 08:59")

        # 直接使用规则要求的目标日期。不能再加 10 年：那会改变星期几，例如
        # 2027-01-11（周一）会变成 2037-01-11（周日），月度的能力 14 必然不通过。
        # 后续候选仍保持「第二个周一」或「12-25」，只向未来推进。
        set_system_datetime(dev, r, target_date, 8, 59)
        r.ok(f"时间已设为 {target_date} 08:59")
        result["target_date"] = str(target_date)
        result["attempt"] = attempt_no

        r.step("息屏等待 60 秒")
        dev.key(KEY_POWER)
        time.sleep(60)

        # 注意：息屏之后必须先 WAKEUP 再解锁。裸 swipe 在灭屏状态下不会唤醒屏幕，
        # 只会把整段等待窗口耗在黑屏+锁屏里，`_confirm_fn` 会一路报
        # 「当前窗口不是桌面（NotificationShade）」直到超时（实测踩过）。
        r.step("唤醒屏幕并上滑解锁")
        dev.key(KEY_WAKEUP)
        if not _wait_screen_on(dev, True, timeout=3.0):
            r.log("警告：唤醒后屏幕仍未点亮")
        _unlock_with_retries(dev, r, unlock_retries=3)
        # 等待窗口里必须保持常亮：这台机 screen_off_timeout=30s，
        # 不 hold 住的话 90~120 秒的等待里屏幕会自己灭掉，卡片根本不会露出来。
        dev.stayon(True)

        # 解锁后发 INIT 激活 brain 规则引擎。组件和 action 都不写死：老固件是
        # brain 的 INIT 广播、新固件得走 DemoHost 的 core.intent.action.INIT 服务，
        # 由 card_inject.init_rules 按设备实际注册的那条通道挑。
        r.step("发送 INIT 激活规则引擎")
        out = card_inject.init_rules(dev, r)
        time.sleep(5)
        if out and not card_inject.dispatch_ok(out):
            r.log(f"INIT 没被接住：{out.strip()[:160]}（继续等卡，规则引擎可能本来就在跑）")
        else:
            r.ok("INIT 已发送")

        r.step(f"等待卡片出现 {wait_sec} 秒…")
        for remain in range(wait_sec, 0, -1):
            r.check()
            if remain % 10 == 0 or remain == 1:
                r.tick(remain)
            time.sleep(1)

        ensure_home_before_confirm(dev, r)
        r.shot("桌面")
        try:
            ok = r.confirm()
            if ok:
                # 桌面已命中：不再展开通知栏、回首页；等异步实拍写完再交还控制。
                _wait_hit_art(r)
        finally:
            # 失败/中断也要把常亮放开，否则用户拿回手机时会一直是常亮状态
            dev.stayon(False)

        result["attempts"].append({"attempt": attempt_no, "target_date": str(target_date),
                                   "confirmed_ok": bool(ok)})
        if not ok:
            # 总结场景的目标是桌面智慧建议卡。原实现失败后还会展开通知栏，
            # 再调用一次同一个桌面识别（最长又 150s），既未验证通知栏，又挤占
            # 后续合规日期的时间预算。因此桌面本轮未命中后直接切换下一日期。
            r.log(f"候选日期 {target_date} 未确认到{label}总结卡片"
                  "（已计入识别失败），本轮不再重复扫描")
            r.check()
            continue

        r.ok("已确认体验报告卡片")
        result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
        result["steps"] = r._no
        result["ok"] = True
        result["summary"] = (
            f"完成。第 {attempt_no}/{len(candidates)} 次候选日期 {target_date} "
            f"触发{label}总结卡片成功，桌面应出现体验报告类卡片。")
        return result

    tried = "、".join(str(item["target_date"]) for item in result["attempts"])
    if not tried:
        raise UiError("没有可用的总结卡片候选日期")
    budget_note = "；已到单次运行时间预算，提前停止切换下一日期" if stopped_for_budget else ""
    raise UiError(f"桌面没有确认到体验报告卡片；已自动尝试 {len(result['attempts'])} 个"
                  f"合规日期：{tried}{budget_note}")


if __name__ == "__main__":
    import sys

    typ = sys.argv[1] if len(sys.argv) > 1 else "monthly"
    wait = int(sys.argv[2]) if len(sys.argv) > 2 else 90
    try:
        out = run(emit=_cli_emit, report_type=typ, wait_sec=wait)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
