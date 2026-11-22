"""LK7k 开机守护：GMS 一旦被重新启用就再禁一次，并顺手踢掉 ZTP 恢复出厂界面。

背景
----
LK7K（TECNO，Android 17，无 root、无 Device Owner）被 Google Zero Touch 企业配置
锁定，会周期性拉起
`com.google.android.gms/.enterprise.zerotouch.ui.FactoryResetActivity`，
不管它就会自动恢复出厂设置（详见 docs/festival_card_repro.md §7）。

Shell 无权单独禁用 ZTP 组件
（`java.lang.SecurityException: Shell cannot change component state ... to 3/2`），
所以唯一的持久解法是整包禁用 GMS：

    adb shell pm disable-user --user 0 com.google.android.gms

但 disabled-user 状态写在 /data 分区，**重装/OTA 后包状态会被重置回 enabled**，
一旦复活 ZTP 又开始倒计时刷机。本脚本常驻做两件事：

  1. 周期性检查 GMS 是否仍是 disabled-user，不是就立刻再禁一次；
  2. 同时盯前台窗口，命中 ZTP 关键词就按 BACK 关掉倒计时界面（兜底）。

两件都要做：只看包状态，可能已有界面在倒计时；只看界面，包已经复活了照样反复弹。

用法
----
    python tools/gms_guard.py --once            # 只跑一遍，排查用
    python tools/gms_guard.py                   # 常驻，Ctrl+C 停止
    python tools/gms_guard.py --interval 2      # 每 2 秒看一次界面
    python tools/gms_guard.py --serial 1647125633004405
    python tools/gms_guard.py --no-dismiss      # 只保证 GMS 禁用，不按 BACK

日志：_gms_guard/guard.log（超过 2MB 自动滚到 guard.log.1）。
开机自启：powershell -ExecutionPolicy Bypass -File tools/install_gms_guard.ps1

踩坑：本脚本由 pythonw.exe 启动，自身没有控制台；子进程如果不带
CREATE_NO_WINDOW，Windows 会给**每一次 adb 调用**分配一个新控制台窗口，
表现就是屏幕上每几秒闪一个黑框、抢走鼠标焦点。所有外部命令必须走 _run()。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LOG_DIR = REPO / "_gms_guard"
LOG_PATH = LOG_DIR / "guard.log"
LOCK_PATH = LOG_DIR / "guard.lock"

GMS = "com.google.android.gms"
ZTP_KEYWORDS = ("FactoryResetActivity", "zerotouch", "ZeroTouch")

# 本守护只对 LK7k 生效。别的机型（比如 X6765）插在同一台电脑上时一律不碰。
# 用 ro.product.model 判定（LK7k 上是 TECNO_LK7k），这样换 USB 口 / 恢复出厂
# 导致 adb serial 变化后依然认得出来；serial 只在日志里做参考。
LK7K_MODEL_KEY = "lk7k"
LK7K_SERIAL_HINT = "1647125633004405"

_model_cache: dict[str, str] = {}
_skipped: set[str] = set()


# ---------------------------------------------------------------- adb 封装
IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000  # Windows: 不给子进程分配控制台窗口


def _run(cmd: list[str], timeout: float):
    """跑外部命令且不弹窗口。

    守护由 pythonw.exe 启动，本进程没有控制台；如果子进程按默认方式创建，
    Windows 会给每次 adb 调用分配一个新的控制台 → 屏幕上每 3 秒闪一个黑框，
    鼠标焦点被打断（用户实测「一直弹 cmd」）。必须显式关掉。
    """
    kwargs = {
        "capture_output": True,
        "timeout": timeout,
        "stdin": subprocess.DEVNULL,
    }
    if IS_WIN:
        kwargs["creationflags"] = CREATE_NO_WINDOW
        try:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = subprocess.SW_HIDE
            kwargs["startupinfo"] = si
        except Exception:
            pass
    return subprocess.run(cmd, **kwargs)


def adb(serial: str | None, *args: str, timeout: float = 20.0) -> str:
    """跑一条 adb 命令，返回 stdout 文本；失败返回空串。"""
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    try:
        r = _run(cmd, timeout)
    except Exception:
        return ""
    return (r.stdout or b"").decode("utf-8", errors="replace").strip()


def list_devices() -> list[str]:
    """返回所有状态为 device（已授权）的 serial。"""
    try:
        out = _run(["adb", "devices"], 20)
    except Exception:
        return []
    text = (out.stdout or b"").decode("utf-8", errors="replace")
    serials = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            serials.append(parts[0])
    return serials


def disabled_packages(serial: str) -> set[str]:
    """当前 disabled-user 的包名集合。"""
    out = adb(serial, "shell", "pm list packages -d")
    return {
        line.strip()[len("package:"):]
        for line in out.splitlines()
        if line.strip().startswith("package:")
    }


def focused_activity(serial: str) -> str:
    """当前前台 Activity；取不到返回空串。"""
    # 注意：`dumpsys window windows` 在 Android 17 上不输出 mCurrentFocus，
    # 只有裸 `dumpsys window`（和 `dumpsys window displays`）才有。
    out = adb(serial, "shell", "dumpsys window | grep mCurrentFocus")
    for line in out.splitlines():
        if "mCurrentFocus" not in line or "/" not in line:
            continue
        # 格式: mCurrentFocus=Window{9529cc u0 com.pkg/com.pkg.Act}
        idx = line.find("u0 ")
        if idx >= 0:
            return line[idx + 3:].rstrip("}").strip()
    return ""


def is_ztp(activity: str) -> bool:
    return bool(activity) and any(kw in activity for kw in ZTP_KEYWORDS)


def device_model(serial: str) -> str:
    """读机型；读不到（设备掉线）不缓存，下次重试。"""
    cached = _model_cache.get(serial)
    if cached:
        return cached
    model = adb(serial, "shell", "getprop ro.product.model").strip()
    if model:
        _model_cache[serial] = model
    return model


def is_lk7k(serial: str) -> bool:
    return LK7K_MODEL_KEY in device_model(serial).lower()


def target_devices(only_serial: str | None, all_devices: bool, log) -> list[str]:
    """挑出本轮要处理的设备。默认只处理 LK7k，其它机型绝不碰。"""
    candidates = [only_serial] if only_serial else list_devices()
    picked = []
    for serial in candidates:
        if all_devices or is_lk7k(serial):
            picked.append(serial)
            continue
        if serial not in _skipped:
            _skipped.add(serial)
            model = device_model(serial) or "未知"
            log(f"[{serial}] 机型 {model} 不是 LK7k → 忽略（本守护只对 LK7k 生效）")
    return picked


# ---------------------------------------------------------------- 日志
class Log:
    def __init__(self, path: Path, echo: bool = True) -> None:
        self.path = path
        self.echo = echo
        path.parent.mkdir(parents=True, exist_ok=True)
        self._rotate()

    def _rotate(self) -> None:
        try:
            if self.path.exists() and self.path.stat().st_size > 2 * 1024 * 1024:
                backup = self.path.with_suffix(".log.1")
                if backup.exists():
                    backup.unlink()
                self.path.rename(backup)
        except Exception:
            pass

    def __call__(self, msg: str) -> None:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        try:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + chr(10))
        except Exception:
            pass
        if self.echo:
            print(line, flush=True)


# ---------------------------------------------------------------- 核心动作
def ensure_gms_disabled(serial: str, log) -> bool:
    """确保 GMS 处于 disabled-user；返回本次是否做过修改（True=刚禁过）。"""
    if GMS in disabled_packages(serial):
        return False
    log(f"[{serial}] GMS 被重新启用了 → 再次禁用")
    out = adb(serial, "shell", f"pm disable-user --user 0 {GMS}")
    if out:
        log(f"[{serial}]   {out.splitlines()[-1][:160]}")
    if GMS in disabled_packages(serial):
        log(f"[{serial}]   OK，已恢复 disabled-user")
        return True
    log(f"[{serial}]   失败：GMS 仍不是 disabled-user，需要人工介入")
    return False


def dismiss_ztp(serial: str, log) -> bool:
    """命中 ZTP 界面就按 BACK；返回是否处理过。"""
    act = focused_activity(serial)
    if not is_ztp(act):
        return False
    log(f"[{serial}] 检测到 ZTP 界面 → BACK 关闭：{act}")
    adb(serial, "shell", "input keyevent KEYCODE_BACK")
    time.sleep(1.0)
    after = focused_activity(serial)
    if is_ztp(after):
        log(f"[{serial}]   未消失（{after}），再按一次 BACK")
        adb(serial, "shell", "input keyevent KEYCODE_BACK")
    return True


def check_once(serial: str, log, dismiss: bool) -> None:
    ensure_gms_disabled(serial, log)
    if dismiss:
        dismiss_ztp(serial, log)


# ---------------------------------------------------------------- 单实例
def acquire_lock():
    """Windows 上独占锁文件，防止重复拉起多个守护进程。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        import msvcrt
    except ImportError:
        return None
    fh = open(LOCK_PATH, "w")
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return False
    return fh


def main() -> int:
    ap = argparse.ArgumentParser(description="GMS 禁用守护 + ZTP 界面自动关闭")
    ap.add_argument("--serial", help="只盯这一台设备；不传则盯所有在线设备（仍然只处理 LK7k）")
    ap.add_argument("--all-devices", action="store_true",
                    help="连非 LK7k 机型一起处理（默认只认 LK7k，别的手机一律不碰）")
    ap.add_argument("--interval", type=float, default=3.0, help="界面轮询间隔秒数（默认 3）")
    ap.add_argument("--check-every", type=int, default=5, help="每 N 次轮询检查一次包状态（默认 5，约 15s）")
    ap.add_argument("--once", action="store_true", help="只检查一遍就退出")
    ap.add_argument("--no-dismiss", action="store_true", help="不监控/不关闭 ZTP 界面")
    ap.add_argument("--quiet", action="store_true", help="不往控制台打印（只写日志）")
    args = ap.parse_args()

    log = Log(LOG_PATH, echo=not args.quiet)
    dismiss = not args.no_dismiss

    if args.once:
        serials = target_devices(args.serial, args.all_devices, log)
        if not serials:
            log("没有找到 LK7k（--all-devices 可跳过机型过滤）")
            return 2
        for serial in serials:
            log(f"[{serial}] 一次性检查")
            check_once(serial, log, dismiss)
        return 0

    lock = acquire_lock()
    if lock is False:
        log("已有守护进程在运行，本次退出")
        return 0

    scope = "所有机型" if args.all_devices else "仅 LK7k"
    log(f"守护启动 interval={args.interval}s check_every={args.check_every} dismiss={dismiss} scope={scope}")
    tick = 0
    while True:
        try:
            serials = target_devices(args.serial, args.all_devices, log)
            if not serials:
                if tick % args.check_every == 0:
                    log("没有可处理的 LK7k 在线，等待…")
            for serial in serials:
                if tick % args.check_every == 0:
                    ensure_gms_disabled(serial, log)
                if dismiss:
                    dismiss_ztp(serial, log)
        except KeyboardInterrupt:
            log("守护停止（Ctrl+C）")
            return 0
        except Exception as exc:  # noqa: BLE001 —— 守护不能因为一次异常就死
            log(f"本轮异常（继续）：{exc!r}")
        tick += 1
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
