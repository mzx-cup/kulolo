"""起床闹钟延迟卡片触发场景（时间管理）。

真实触发配方（2026-12 实测，_alarm_probe.py 验证 10/10 出卡）：
  1. 刷机后预热：把时间调到周三 22:00，保持亮屏 N 分钟，生成使用/窗口数据
     （日常已有使用数据可设 0）。
  2. 设置并启用每天 04:01 的闹钟。
  3. 把系统时间调到周三 23:33，**保持解锁 + 亮屏活跃使用到 23:40:30**。
     不能息屏：23:40 slot 评估时 TAB.SleepLateMatchHelper
     isCurrentWindowUnlockScreenActive 检查的是 [23:30,23:40) 窗口内的
     解锁亮屏活跃时长；旧配方「23:39 息屏 60 秒」把活跃时长清零
     （duration=0 endState=false → isLateSleep: screen not active），不出卡。
  4. 23:40:02 规则评估通过即出卡；截图 → 桌面/通知栏确认 → 解锁。

闹钟通过系统 SET_ALARM intent 直接创建（SKIP_UI），不依赖时钟 App UI。
同一天该卡只下发一次（isTodayChecked 当日频控），连跑请把日期顺延 7 天。

可独立运行： python scenario_alarm.py [预热分钟] [活跃保持秒数]
"""
from __future__ import annotations

import datetime as _dt
import re
import time

import app.domain.locale_kit as locale_kit
from app.devices.phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _fast_unlock,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    disconnect_network,
    ensure_home_before_confirm,
    restart_brain,
    restore_network,
    set_system_datetime,
)

DESKCLOCK_PKG = "com.transsion.deskclock"
ALARM_CLOCK_PKG = "com.android.deskclock"
ALARM_HOUR = 4
ALARM_MINUTE = 1
WARMUP_HOUR = 22
TEST_HOUR = 23
TEST_MINUTE = 33       # 23:33 起保持解锁亮屏活跃，覆盖 [23:30,23:40) 评估窗口
_WEDNESDAY = 2         # date.weekday(): Monday=0


def _next_wednesday(today: _dt.date) -> _dt.date:
    """今天就是周三就用今天，否则取最近的周三。"""
    delta = (_WEDNESDAY - today.weekday()) % 7
    return today + _dt.timedelta(days=delta)


def _set_daily_alarm(dev: Device, r: Runner,
                     hour: int = ALARM_HOUR, minute: int = ALARM_MINUTE) -> str:
    """用 SET_ALARM intent 创建每天 hour:minute 的闹钟，并校验。

    校验走时钟 App 自己的 logcat（`TAG_GeminiFuncHelper: addAlarm: status=1
    ... hour=4, minutes=5` + `addAlarm Success`），**不用 dumpsys alarm**：
    dumpsys 的 `Alarm clock:` 段落只列出「下一个即将触发」的那一条，设备上
    还挂着别的闹钟（比如 wake_alarm_delay 留下的 04:01）时，新建的 04:05
    根本不会出现在里面，会被误判成「没创建成功」。
    另外阿拉伯语系统下 dumpsys 的 triggerTime 是阿拉伯-印度数字
    （实测 `٢٠٢٦-٠١-٠٨ ٠٤:٠١:٠٠.٠٠٠`），也得先归一化——logcat 走同一条路径处理。
    """
    r.step(f"设置并启用每日闹钟 {hour:02d}:{minute:02d}")
    cmd = (
        "am start -a android.intent.action.SET_ALARM"
        f" --ei android.intent.extra.alarm.HOUR {hour}"
        f" --ei android.intent.extra.alarm.MINUTES {minute}"
        " --eia android.intent.extra.alarm.DAYS 1,2,3,4,5,6,7"
        " --ez android.intent.extra.alarm.SKIP_UI true"
        f" -p {DESKCLOCK_PKG}"
    )
    dev.shell("logcat -c")            # 清掉历史，只认这一次新增的闹钟
    out = dev.shell(cmd)
    if "Error" in out or "Exception" in out:
        raise UiError(f"创建每日闹钟失败：{out.strip()[:300]}")

    pat = re.compile(
        r"addAlarm:\s*status=(\d+).*?enabled=(\w+).*?"
        rf"hour=(\d+),\s*minutes=(\d+)", re.S)
    ok_pat = re.compile(r"addAlarm Success")
    deadline = time.time() + 12.0
    found = None
    while time.time() < deadline:
        time.sleep(1.0)
        log = locale_kit.to_ascii_digits(dev.shell("logcat -d -s TAG_GeminiFuncHelper"))
        for m in pat.finditer(log):
            if (int(m.group(3)), int(m.group(4))) == (hour, minute) \
                    and m.group(2).lower() == "true":
                found = m
                break
        if found is not None and ok_pat.search(log):
            break
    if found is None:
        raise UiError(
            f"闹钟设置后时钟 App 没有确认创建 {hour:02d}:{minute:02d} "
            f"的闹钟（logcat 里没有 addAlarm status=1），时钟 App 可能未响应 SET_ALARM")
    r.ok(f"每日闹钟已启用，时钟 App 确认创建 {hour:02d}:{minute:02d}（每天）")
    return f"{hour:02d}:{minute:02d}"


_restart_brain = restart_brain  # 向后兼容：历史引用保留


def _warm_up(dev: Device, r: Runner, day: _dt.date, minutes: int) -> None:
    """刷机预热：周三 22:00 亮屏保持 N 分钟，生成使用/窗口数据。"""
    if minutes <= 0:
        r.log("跳过刷机预热（warmup_min=0，适用于已正常使用过的设备）")
        return
    r.step(f"刷机后预热：{WARMUP_HOUR}:00 亮屏保持 {minutes} 分钟")
    set_system_datetime(dev, r, day, WARMUP_HOUR, 0)
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=3.0)
    time.sleep(0.8)
    _fast_unlock(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.5)
    dev.stayon(True)
    r.log("保持亮屏，可正常使用手机，让系统生成 10 分钟使用/窗口数据")

    total = minutes * 60
    for elapsed in range(total):
        r.check()
        remain = total - elapsed
        if elapsed % 30 == 0 or remain == 1:
            r.tick(remain)
        time.sleep(1)
    # 只改时间并保持亮屏，不再额外读时间/做预热校验。
    r.ok("预热完成")


def _wait_card(dev: Device, r: Runner, day: _dt.date, wait_sec: int,
               unlock_retries: int) -> str:
    """调到周三 23:33，做一次息屏/亮屏/解锁转换后保持活跃覆盖到 23:40:30。

    [23:30,23:40) 窗口桶必须有 screen/screenLock 感知记录：23:40 slot 评估
    （isCurrentWindowUnlockScreenActive duration/endState）只在窗口内发生过真实
    屏幕转换时才写入这两个域——全程亮屏零转换的旧配方恒 duration=0
    endState=false 不出卡（实测根因）。窗口内做一次息屏→亮屏→解锁循环产生
    记录后，再保持解锁亮屏活跃到 23:40:30，保证窗口末态 active。
    """
    r.step(f"系统时间调到周三 {TEST_HOUR:02d}:{TEST_MINUTE:02d}，"
           f"保持解锁亮屏活跃 {wait_sec} 秒（覆盖到 23:40:30）")
    set_system_datetime(dev, r, day, TEST_HOUR, TEST_MINUTE)

    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=3.0)
    time.sleep(0.8)
    _fast_unlock(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.5)
    dev.stayon(True)

    # 窗口内做一次息屏/亮屏/解锁循环，产生 screen_status 感知记录：
    # 没有记录时窗口桶缺 screen/screenLock 域，
    # isCurrentWindowUnlockScreenActive 恒 duration=0 endState=false。
    r.log("窗口内息屏/亮屏/解锁一次，产生屏幕状态感知记录")
    dev.stayon(False)
    time.sleep(0.3)
    dev.key(223)            # 息屏 → screen_status 记录
    time.sleep(8)
    dev.key(KEY_WAKEUP)     # 亮屏 → screen_status 记录
    time.sleep(2)
    dev.stayon(True)
    _fast_unlock(dev, r)    # 解锁 → screenLock=0 + screenUnlockCount 记录
    dev.key(KEY_HOME)
    time.sleep(8)           # 等感知记录落桶（实测延迟 2~6 秒）
    r.log("已解锁，保持亮屏活跃使用，等待 23:40 规则评估出卡")

    for elapsed in range(wait_sec):
        r.check()
        remain = wait_sec - elapsed
        if elapsed % 30 == 0 or remain == 1:
            r.tick(remain)
        if elapsed % 20 == 0:
            dev.key(KEY_WAKEUP)       # 防意外息屏，保持窗口活跃
        time.sleep(1)

    now = dev.shell("date '+%H:%M:%S'").strip()
    dev.stayon(True)
    time.sleep(1.0)
    r.shot("23:40 卡片")
    r.ok(f"设备时间 {now}，活跃窗口已覆盖 23:40 评估点")

    _unlock_with_retries(dev, r, unlock_retries)
    dev.stayon(True)
    time.sleep(0.8)
    ensure_home_before_confirm(dev, r)
    r.shot("解锁后")
    r.step("确认起床闹钟延迟卡片是否出现（已自动解锁到桌面）")
    if r.confirm():
        r.ok("桌面已检查到卡片")
        return "桌面"

    r.log("桌面未确认，展开通知栏再检查")
    dev.shell("cmd statusbar expand-notifications")
    time.sleep(1.0)
    r.shot("通知栏卡片")
    ok = r.confirm()
    dev.shell("cmd statusbar collapse")
    time.sleep(0.4)
    if not ok:
        raise UiError("桌面和通知栏都没有确认到「起床闹钟延迟」卡片")
    ensure_home_before_confirm(dev, r)
    r.ok("通知栏已看到卡片")
    return "通知栏"


def run(dev: Device | None = None, emit=None, *, warmup_min: int = 0,
        wait_sec: int = 450, unlock_retries: int = 3, method: str = "real",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    # 时间管理三张卡片：第一步就断网。卡片只靠本地时间 + 本地闹钟判定，
    # 联网会引入在线时长之类的额外条件，把触发结果搞脏。
    disconnect_network(dev, r)
    try:
        return _run_trigger(dev, r, warmup_min=warmup_min, wait_sec=wait_sec,
                            unlock_retries=unlock_retries, method=method)
    finally:
        restore_network(dev, r)


def _run_trigger(dev: Device, r: Runner, *, warmup_min: int, wait_sec: int,
                 unlock_retries: int, method: str) -> dict:
    # Mock 触发：装 TransAtomicBrain → 点「MOCK 睡得有点晚卡」→ 回桌面出卡。
    # 不建闹钟、不改系统时间、不息屏等待，几秒钟就能出卡。
    if method == "mock":
        from app.scenarios.scenario_atomic_mock import run_mock
        result = run_mock(dev, r, "delay", wait_sec)
        result["warmup_min"] = 0
        return result
    if method != "real":
        raise UiError(f"未知触发方式 {method!r}，只能是 real / mock")

    # 预热 0 分钟（跳过预热）是新配方：日常已有使用数据的设备不需要再刷机预热，
    # 实测 23:33 窗口内做一次息屏/亮屏/解锁转换就能拿到 screen 感知记录，照样出卡。
    if not (0 <= warmup_min <= 30):
        raise UiError("warmup_min 必须在 0~30 分钟之间："
                      "0 表示跳过预热（适用于已正常使用过的设备），"
                      "10~30 是 QA 原配方")
    if not (450 <= wait_sec <= 900):
        raise UiError("wait_sec（活跃保持）必须在 450~900 秒之间，"
                      "至少覆盖 23:33→23:40:30 的评估窗口")

    today = device_date(dev)
    day = _next_wednesday(today)

    # 设时间拨到过去之前，先重启 brain 清空内存态窗口桶，否则 screen_status
    # 事件会被 `drop out-of-order event` 丢弃（未来时间戳污染，见 _restart_brain）。
    _restart_brain(dev, r)

    result = {
        "device_today": today.isoformat(),
        "test_date": day.isoformat(),
        "alarm": f"{ALARM_HOUR:02d}:{ALARM_MINUTE:02d}",
        "warmup_min": warmup_min,
        "wait_sec": wait_sec,
    }
    r.log(f"目标：周三 {day} {TEST_HOUR:02d}:{TEST_MINUTE:02d} 起活跃到 23:40:30，"
          f"每日闹钟 {ALARM_HOUR:02d}:{ALARM_MINUTE:02d}")

    # 按测试说明：先有 10 分钟正常使用数据，再设置每日闹钟。
    _warm_up(dev, r, day, warmup_min)

    # 闹钟创建/启用后再把时间拨到 23:33 进入活跃窗口。
    result["alarm_next"] = _set_daily_alarm(dev, r)
    result["confirmed_on"] = _wait_card(dev, r, day, wait_sec, unlock_retries)

    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。每日闹钟 {ALARM_HOUR:02d}:{ALARM_MINUTE:02d} 已启用；"
        f"系统时间已调到周三 {day} {TEST_HOUR:02d}:{TEST_MINUTE:02d}，"
        f"解锁亮屏活跃 {wait_sec}s 覆盖 23:40 评估点，起床闹钟延迟卡片应在桌面/通知栏出现。")
    return result


if __name__ == "__main__":
    import sys

    kwargs = {}
    if len(sys.argv) > 1:
        kwargs["warmup_min"] = int(sys.argv[1])
    if len(sys.argv) > 2:
        kwargs["wait_sec"] = int(sys.argv[2])
    try:
        out = run(emit=_cli_emit, **kwargs)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
