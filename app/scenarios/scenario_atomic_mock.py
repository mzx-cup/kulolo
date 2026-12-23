"""时间管理三张卡片的 Mock 触发方式（Transsion 内部 atomicbrain debug App）。

真实触发要先建/关闹钟、把系统时间拨到特定星期几、再息屏等待，一步不对就不出卡；
Mock 触发只是让 atomicbrain 直接注入一条事件，等价于系统自己判定出了场景：

  1. 按按钮能力选择并按需安装 `com.transsion.atomicbrain`
  2. `am start -n com.transsion.atomicbrain/.debug.Test` 打开调试页
  3. 按 resource-id 点对应 mock 按钮（睡眠晚 / 工作日开闹 / 休息日关闹）
  4. 唤醒 + 上滑解锁 → 按 HOME 回桌面 → 等 N 秒 → 截图 → 前端确认

不修改系统时间、不创建闹钟、不息屏等待，所以跑一次只要十几秒。
"""
from __future__ import annotations

import time

from app.devices.phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

from app.devices.brain_packages import BUTTONS, PACKAGE as ATOMIC_PACKAGE, ensure_installed
from app.scenarios.scenario_birthday import Runner, _unlock_with_retries, _wait_screen_on, ensure_home_before_confirm

ATOMIC_ACTIVITY = f"{ATOMIC_PACKAGE}/.debug.Test"

# kind -> (mock 按钮 resource-id, 按钮文案, 卡片名)
MOCK_BUTTONS = {
    "delay": (BUTTONS["delay"], "MOCK 睡得有点晚卡", "起床闹钟延迟卡片"),
    "open": (BUTTONS["open"], "MOCK 工作日开闹卡", "提前打开提示卡片"),
    "close": (BUTTONS["close"], "MOCK 休息日关闹卡", "提前关闭提示卡片"),
}

OPEN_TIMEOUT = 20.0


def open_mock_page(dev: Device, r: Runner) -> None:
    """拉起 debug 调试页，等到 mock 按钮那一屏渲染出来。"""
    r.step("打开 TransAtomicBrain 调试页")
    if dev.keyguard_showing():
        _unlock_with_retries(dev, r, unlock_retries=3, wake=True)
    out = dev.shell(f"am start -n {ATOMIC_ACTIVITY}")
    if "Error" in out or "Exception" in out:
        raise UiError(f"启动 {ATOMIC_ACTIVITY} 失败：{out.strip()[:300]}")
    dev.wait_focus("atomicbrain", timeout=OPEN_TIMEOUT)
    time.sleep(0.6)
    r.ok(dev.focus())


def tap_mock(dev: Device, r: Runner, kind: str) -> tuple[str, str, str]:
    """按 resource-id 点 mock 按钮（找不到时退回按文案精确匹配）。"""
    if kind not in MOCK_BUTTONS:
        raise UiError(f"未知 mock 类型 {kind!r}，只能是 {sorted(MOCK_BUTTONS)}")
    rid, label, card = MOCK_BUTTONS[kind]
    r.step(f"点击 mock 按钮：{label}")
    try:
        node = dev.wait_node(timeout=12.0, rid=rid)
    except UiError:
        r.log(f"按 resource-id {rid} 没找到，改按文案查找")
        node = dev.wait_node(timeout=6.0, text=label)
    dev.tap_node(node, 0.8)
    time.sleep(1.0)
    r.ok(f"已点击「{node.text or label}」{node.center}")
    return rid, label, card


def back_to_desktop(dev: Device, r: Runner) -> None:
    """唤醒 + 上滑解锁 + HOME。

    点完 mock 按钮时 debug App 仍在前台，且屏幕常常已经灭掉/上锁；
    直接按 HOME 只会落到 NotificationShade 的锁屏面，必须先解锁。
    """
    r.step("唤醒解锁并回到桌面")
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=3.0)
    time.sleep(0.4)
    _unlock_with_retries(dev, r, unlock_retries=3)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    focus = dev.focus()
    if "launcher" not in focus.lower():
        r.log(f"按 HOME 后焦点仍在 {focus}，再按一次")
        dev.key(KEY_HOME)
        time.sleep(0.8)
        focus = dev.focus()
    if "launcher" not in focus.lower():
        raise UiError(f"按 HOME 后没回到桌面，当前窗口 {focus!r}")
    dev.stayon(True)
    r.ok(focus)


def wait_and_confirm(dev: Device, r: Runner, wait_sec: int, card_title: str) -> str:
    """回桌面后等 wait_sec 秒让系统刷新智慧建议，再截图交前端确认。"""
    r.step(f"等待 {wait_sec} 秒检查{card_title}")
    for remain in range(wait_sec, 0, -1):
        r.check()
        r.tick(remain)
        time.sleep(1)
    time.sleep(1.0)
    ensure_home_before_confirm(dev, r)
    r.shot(f"Mock · {card_title}")

    r.step(f"确认{card_title}是否出现")
    if r.confirm():
        r.ok("桌面已确认卡片")
        return "桌面"

    r.log("桌面未确认，展开通知栏再检查")
    dev.shell("cmd statusbar expand-notifications")
    time.sleep(1.0)
    r.shot("通知栏")
    ok = r.confirm()
    dev.shell("cmd statusbar collapse")
    time.sleep(0.4)
    if not ok:
        raise UiError(f"Mock 触发后，桌面和通知栏都没有确认到「{card_title}」")
    ensure_home_before_confirm(dev, r)
    r.ok("通知栏已确认卡片")
    return "通知栏"


def run_mock(dev: Device, r: Runner, kind: str, wait_sec: int) -> dict:
    """完整 Mock 流程，返回可直接作为场景结果的 dict。

    wait_sec 在本路径下表示「回桌面后等待秒数」，上限压到 30 秒：
    mock 注入是即时的，再等下去只是让用户多等。
    """
    wait = max(5, min(int(wait_sec), 30))
    if wait != int(wait_sec):
        r.log(f"Mock 路径等待时间压到 {wait} 秒（mock 注入是即时的，不必久等）")
    _rid, label, card = MOCK_BUTTONS[kind]
    r.log(f"触发方式：Mock（{label}），不改系统时间、不建闹钟、不息屏等待")

    ensure_installed(dev, r, kind)
    open_mock_page(dev, r)
    tap_mock(dev, r, kind)
    back_to_desktop(dev, r)
    where = wait_and_confirm(dev, r, wait, card)

    dev.stayon(False)
    return {
        "method": "mock",
        "mock_kind": kind,
        "mock_button": label,
        "wait_sec": wait,
        "confirmed_on": where,
        "device_time_after": dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip(),
        "steps": r._no,
        "ok": True,
        "triggered": True,
        "summary": (
            f"完成。已通过 Mock 触发「{card_title_of(kind)}」："
            f"在 TransAtomicBrain 里点「{label}」后回桌面，{where}已确认卡片。"),
    }


def card_title_of(kind: str) -> str:
    return MOCK_BUTTONS[kind][2]


if __name__ == "__main__":
    import sys

    from app.scenarios.scenario_birthday import _cli_emit

    where = sys.argv[1] if len(sys.argv) > 1 else "delay"
    d = Device()
    rr = Runner(d, _cli_emit)
    d.log = rr.log
    try:
        print("\n完成：", run_mock(d, rr, where, 15))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
