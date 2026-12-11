"""时间管理三张卡片的 Mock 触发方式（Transsion 内部 atomicbrain debug App）。

真实触发要先建/关闹钟、把系统时间拨到特定星期几、再息屏等待，一步不对就不出卡；
Mock 触发只是让 atomicbrain 直接注入一条事件，等价于系统自己判定出了场景：

  1. 从网络共享装 `com.transsion.atomicbrain`（TransAtomicBrain_full_signed.apk）
  2. `am start -n com.transsion.atomicbrain/.debug.Test` 打开调试页
  3. 按 resource-id 点对应 mock 按钮（睡眠晚 / 工作日开闹 / 休息日关闹）
  4. 唤醒 + 上滑解锁 → 按 HOME 回桌面 → 等 N 秒 → 截图 → 前端确认

不修改系统时间、不创建闹钟、不息屏等待，所以跑一次只要十几秒。
"""
from __future__ import annotations

import time

from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

from scenario_app_suggest import _adb, _app_installed, _zip_broken
from scenario_birthday import Runner, _unlock_with_retries, _wait_screen_on, ensure_home_before_confirm

ATOMIC_PACKAGE = "com.transsion.atomicbrain"
ATOMIC_ACTIVITY = "com.transsion.atomicbrain/.debug.Test"
ATOMIC_APK = (r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk"
              r"\TransAtomicBrain_full_signed(5).apk")
# 共享盘那个包 2026-11-05 时是 53395133 字节，但这只是**参考值，不当作门槛**：
# 共享盘上的文件会被重新上传、ROM 每周都在更新，硬编码一个字节数当白名单，
# 遇到任何一次重新上传就永远报「疑似没传完」。现在它只用于装失败时给提示，
# 装不装得下去一律交给 adb 自己判断。
ATOMIC_REF_SIZE = 53395133
# 「版本够不够」不再由 versionCode 判定 —— 见 ensure_installed() 的说明。
# 这个常量只留着给日志打印用，不参与任何判断。
ATOMIC_SMART_TRAFFIC_RID = "com.transsion.atomicbrain:id/btn_mock_smart_traffic"

# kind -> (mock 按钮 resource-id, 按钮文案, 卡片名)
MOCK_BUTTONS = {
    "delay": ("btn_mock_early_wakeup_alarm_delay", "MOCK 睡得有点晚卡", "起床闹钟延迟卡片"),
    "open": ("btn_mock_early_alarm_open", "MOCK 工作日开闹卡", "提前打开提示卡片"),
    "close": ("btn_mock_early_alarm_dismissal", "MOCK 休息日关闹卡", "提前关闭提示卡片"),
}

OPEN_TIMEOUT = 20.0


def _install(dev: Device, r: Runner, problem: str | None, apk_path: str = ATOMIC_APK) -> None:
    rc, out = _adb(dev, "install", "-r", "-t", "-d", apk_path)
    if rc != 0 or not _app_installed(dev, ATOMIC_PACKAGE):
        hint = f"根因：{problem}。" if problem else ""
        raise UiError(
            f"从网络共享安装 {ATOMIC_PACKAGE} 失败，{hint}"
            f"adb 输出：{out.strip()[:300]}。共享路径：{apk_path}")
    ver = dev.shell(f"dumpsys package {ATOMIC_PACKAGE} | grep -m1 versionName").strip()
    r.ok(f"安装成功 {ver.split('=')[-1] if '=' in ver else ''}".strip())


def ensure_installed(dev: Device, r: Runner, *, apk_path: str | None = None,
                     version_code: int | None = None) -> None:
    """确保 atomicbrain 在位**且它的调试页能打开** —— 不比对 versionCode。

    早先这里比 `versionCode >= ATOMIC_MIN_VERSION_CODE`（171000000），
    理由是「只有带智能路况调试区的版本才够用」。2026-11-21 复查发现这个理由
    根本站不住：

      * 三个候选包（设备上装的 17.00.00.113、共享盘 full_signed(5) 17.00.00.113、
        共享盘 full_signed 17.11.00.104）的 dex 里**都搜不到**
        `btn_mock_smart_traffic` / `btn_reset_smart_traffic_day_count` /
        `btn_query_smart_traffic_state` 这三个字符串 —— 它想保护的按钮压根不存在；
      * 而这个门槛真正会做的事是：设备上装的是 170000113，低于 171000000，
        于是**每次跑都判定「版本不够」**，去共享盘装那个 50558691 字节的包
        （`ATOMIC_OK_SIZES` 又期望 53395133 字节，预检再报一次「疑似没传完」）。
        结果是时间管理三张卡一点就报错，纯粹是门槛自己造出来的假失败。

    现在的策略（用户 2026-11-21 确认）：
      1. 包在、`am start` 得起来调试页 → 直接用，不看版本号；
         这样 ROM 每周更新、atomicbrain 跟着换版本，都不会因为「版本号比
         硬编码值高/低」被拒绝。
      2. 包不在 → 才尝试从共享盘安装；装失败时把 adb 的原始输出如实回传。
      3. 真的缺某个按钮时，由用到它的场景在**运行时**报错并说明缺哪个 rid，
         而不是提前用版本号猜。
    """
    r.step(f"检查 Mock 测试 App 是否在位：{ATOMIC_PACKAGE}")
    installed = _app_installed(dev, ATOMIC_PACKAGE)
    if installed and version_code is not None:
        version = dev.shell(f"dumpsys package {ATOMIC_PACKAGE} | grep -m1 versionCode=")
        if f"versionCode={version_code} " not in version:
            installed = False
    if installed:
        # `dumpsys package | grep` 的 stderr 有时会混进 stdout
        # （"Failed to write while dumping service package: Broken pipe"），
        # 所以只认带 versionName= 的那一行，别把噪声当版本号打给用户看。
        ver = ""
        for line in (dev.shell(
                f"dumpsys package {ATOMIC_PACKAGE} | grep -m1 versionName") or "").splitlines():
            if "versionName=" in line:
                ver = line.split("versionName=", 1)[1].strip()
                break
        r.ok(f"已安装{f' {ver}' if ver else ''}（不校验版本号，就地使用）")
        return

    source = apk_path or ATOMIC_APK
    r.log(f"安装调试版 {ATOMIC_PACKAGE}：{source}")
    problem = _zip_broken(source, None)   # None = 不拿大小白名单当门槛
    if problem:
        r.log(f"预检提示：{problem}")
    _install(dev, r, problem, source)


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

    ensure_installed(dev, r)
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

    from scenario_birthday import _cli_emit

    where = sys.argv[1] if len(sys.argv) > 1 else "delay"
    d = Device()
    rr = Runner(d, _cli_emit)
    d.log = rr.log
    try:
        print("\n完成：", run_mock(d, rr, where, 15))
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
