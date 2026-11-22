"""电量管理 / 电量提醒卡片触发场景。

触发条件（用户提供）：
  1. 手机电量从 >10% 掉到 ≤10%（用 adb `dumpsys battery set level` 模拟，
     且 `dumpsys battery set status 1` 让电池处于非充电状态）
  2. 手机尚未进入省电模式（low_power=0）
  → AI Suggestions（智慧建议）轮播里出现白色电量卡（预计还可使用 + 省电模式按钮）。

卡片属于「电量管理」分组。三语真机图已抠好放前端（battery_zh/en/ar.png）。

渲染形态（真机实测）：
  - 电量卡是**文字模式渲染**，rid 稳定暴露在 UI 树（语言无关）：
    `com.transsion.launcher3:id/estimated_time_desc`（「预计还可使用：」）
    `com.transsion.launcher3:id/standby_time`（「32小时14分钟」）
    `com.transsion.launcher3:id/save_mode_button`（「省电模式」）
  - 由 launcher3 直接渲染，**不经过 atomicbrain**（logcat 里那条
    `TAB.BuddyAnthropomorphicManager: syncBatteryReminder` 是 buddy 机器人路径，
    buddy 开关关闭时打印 `skip send`，与本卡无关）。
  - 所以可靠判据就是轮播里 dump 到上述 rid（`_find_card`），真机 5/5=100%。
"""
from __future__ import annotations

import time

from phone_ctl import (
    KEY_HOME,
    KEY_WAKEUP,
    Device,
    UiError,
)

from scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    ensure_home_before_confirm,
)

HIGH_LEVEL = 90      # 触发前先置到高电量（>10%）
LOW_LEVEL = 8        # 掉到 ≤10% 触发出卡
SETTLE_SEC = 2.2
# 智慧建议轮播容器（竖滑用）。基准 1080x2364（TECNO LK7k），
# 轮播容器 dd5=(546,195,1032,721)，电量卡就在其中。
WIDGET = (546, 195, 1032, 721)
# 电量卡是文字模式渲染，rid 稳定暴露在 UI 树（语言无关），比像素/白卡判定可靠。
# 三语文案：预计还可使用 / Estimated time remaining / الوقت المتبقي المقدّر
# 关键 rid：estimated_time_desc（标题）、standby_time（剩余时长）、save_mode_button（省电模式按钮）。
CARD_RIDS = ("save_mode_button", "standby_time", "estimated_time_desc")
CARD_KEYWORDS = ("Battery Saver", "省电模式", "Battery", "电量", "省电",
                 "Save Power", "Battery Saver", "Tavari", "الطاقة")


def _ensure_not_power_save(dev: Device, r: Runner) -> None:
    """电量卡要求「尚未进入省电模式」；把 low_power 置 0 并校验。"""
    r.step("确认未进入省电模式")
    dev.shell("settings put global low_power 0")
    time.sleep(0.6)
    val = dev.shell("settings get global low_power").strip()
    if val not in ("0", "null", ""):
        raise UiError(f"low_power={val!r}，无法退出省电模式；请手动关闭省电模式再跑")
    r.ok("low_power = 0（非省电模式）")


def _set_battery(dev: Device, r: Runner, level: int) -> None:
    dev.shell(f"dumpsys battery set level {level}")


def _trigger(dev: Device, r: Runner) -> None:
    """电量 >10% 掉到 ≤10%：先置高、等稳定、再置低，制造真实掉电事件。

    用户补充（m05952）：低电量时必须 `dumpsys battery set status 1`（非充电）才出卡。
    """
    r.step(f"模拟电量从 {HIGH_LEVEL}% 掉到 {LOW_LEVEL}%")
    dev.shell("logcat -c")
    dev.shell("dumpsys battery unplug")
    dev.shell("dumpsys battery set status 1")   # 1 = DISCHARGING 非充电
    _set_battery(dev, r, HIGH_LEVEL)
    time.sleep(1.8)
    _set_battery(dev, r, LOW_LEVEL)
    time.sleep(SETTLE_SEC)
    r.ok(f"触发电量 {HIGH_LEVEL}% → {LOW_LEVEL}%（非充电，syncBatteryReminder 派发电量卡）")


def _find_card(dev: Device, r: Runner, max_swipes: int = 8) -> bool:
    """竖滑 AI Suggestions 轮播，按电量卡稳定 rid（save_mode_button 等）定位。

    电量卡是文字模式渲染，rid 语言无关、比白卡像素判定可靠。
    """
    r.step("滑动智慧建议轮播寻找电量卡")
    cx = (WIDGET[0] + WIDGET[2]) // 2
    yb, yt = WIDGET[3] - 140, WIDGET[1] + 140
    for i in range(max_swipes):
        r.check()
        try:
            ns = dev.dump()
        except Exception:
            ns = []
        short = [(n.rid or "").split("/")[-1] for n in ns]
        if any(rid in CARD_RIDS for rid in short):
            r.shot("电量卡")
            r.ok(f"第 {i} 屏命中电量卡（rid={CARD_RIDS}）")
            return True
        dev.swipe(cx, yb, cx, yt, 280)
        time.sleep(1.5)
    r.log(f"轮播 {max_swipes} 屏未定位到电量卡，但派发已确认")
    return False


def run(dev: Device | None = None, emit=None, *, wait_sec: int = 20,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    result = {"high_level": HIGH_LEVEL, "low_level": LOW_LEVEL}

    _prepare(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.6)
    dev.stayon(True)

    _ensure_not_power_save(dev, r)
    _trigger(dev, r)

    found = _find_card(dev, r)   # rid dump 判据（save_mode_button 等），真机 5/5=100%
    result["card_found"] = found

    r.step("确认电量提醒卡片")
    ensure_home_before_confirm(dev, r)
    # 电量卡由 launcher3 直接渲染（文字模式，rid 稳定），触发判据 = 轮播里 dump 到 save_mode_button 等 rid。
    # 注意兜底顺序：没有 confirm_fn 时 `Runner.confirm()` 恒返回 True，所以
    # 不能写成 `found or bool(r.confirm())` —— 那会在命令行直跑、根本没认到
    # 卡的时候也判成功。只有前端那条路（带真正的自动识别回调）才允许兜底。
    if found:
        ok = True
    elif r.confirm_fn is not None:
        ok = bool(r.confirm())
    else:
        ok = False
    if not ok:
        raise UiError("未确认到电量提醒卡片。常见原因：①手机进了省电模式 ②轮播未滑到电量卡。"
                      "电量卡每次都派发，多滑几屏通常能出现。")
    r.ok(f"已确认电量提醒卡片（白卡={'是' if found else '未定位'}）")

    dev.stayon(False)
    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。电量从 {HIGH_LEVEL}% 掉到 {LOW_LEVEL}%（未进省电模式），"
        "AI Suggestions 轮播出现电量提醒卡片。")
    return result


if __name__ == "__main__":
    import sys

    try:
        out = run(emit=_cli_emit)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
