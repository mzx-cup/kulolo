"""常驻监控：检测到 Google Zero Touch 恢复出厂界面就自动按 BACK 关闭。

背景
----
LK7K 被 Google Zero Touch 企业配置锁定（ZeroTouchDeviceAdmin），会不定期
弹出 `com.google.android.gms/.enterprise.zerotouch.ui.FactoryResetActivity`，
如果不管它就会自动恢复出厂。设备非 root 无法移除该管理员，所以用此脚本
持续监控并自动关闭该界面。

用法
----
    python tools/auto_dismiss_ztp.py                  # 默认监控第一台在线设备
    python tools/auto_dismiss_ztp.py --serial xxx     # 指定设备
    python tools/auto_dismiss_ztp.py --interval 2     # 每 2 秒检查一次

脚本会一直运行，按 Ctrl+C 停止。建议配合 bat 一键启动。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 要检测的 Activity 全名
ZTP_ACTIVITY = "com.google.android.gms/.enterprise.zerotouch.ui.FactoryResetActivity"
# 兜底：也检测其他可能的企业恢复出厂界面
ZTP_KEYWORDS = ["FactoryResetActivity", "zerotouch", "ZeroTouch"]


def get_focused_activity(serial: str) -> str:
    """返回当前前台 Activity 全名，失败返回空字符串。"""
    try:
        r = subprocess.run(
            ["adb", "-s", serial, "shell",
             "dumpsys window | grep mCurrentFocus"],
            capture_output=True, timeout=10,
        )
        out = (r.stdout or b"").decode("utf-8", errors="replace")
        # 格式: mCurrentFocus=Window{xxx u0 com.pkg/com.pkg.Activity}
        for line in out.splitlines():
            if "mCurrentFocus" in line and "/" in line:
                # 提取 com.pkg/com.pkg.Activity 部分
                start = line.find("u0 ")
                if start >= 0:
                    activity = line[start + 3:].rstrip("}").strip()
                    return activity
    except Exception:
        pass
    return ""


def dismiss(serial: str) -> bool:
    """按 BACK 关闭当前界面。"""
    try:
        subprocess.run(
            ["adb", "-s", serial, "shell", "input keyevent KEYCODE_BACK"],
            capture_output=True, timeout=10,
        )
        return True
    except Exception:
        return False


def is_ztp(activity: str) -> bool:
    """判断是否是零触碰恢复出厂界面。"""
    if not activity:
        return False
    for kw in ZTP_KEYWORDS:
        if kw in activity:
            return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="自动关闭 Google ZTP 恢复出厂界面")
    ap.add_argument("--serial", help="设备 serial；不传则自动取第一台在线")
    ap.add_argument("--interval", type=float, default=3.0, help="检查间隔秒数（默认 3）")
    args = ap.parse_args()

    serial = args.serial
    if not serial:
        try:
            r = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=10)
            for line in r.stdout.strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) == 2 and parts[1] == "device":
                    serial = parts[0]
                    break
        except Exception:
            pass

    if not serial:
        print("[ERROR] 没有在线的 adb 设备，请先连接手机。", file=sys.stderr)
        return 2

    print(f"[*] 监控设备 {serial}，每 {args.interval}s 检查一次 ZTP 界面...")
    print(f"[*] 检测到 '{ZTP_ACTIVITY}' 自动按 BACK 关闭。按 Ctrl+C 停止。\n")

    dismissed_count = 0
    while True:
        activity = get_focused_activity(serial)
        if is_ztp(activity):
            ts = time.strftime("%H:%M:%S")
            print(f"  [{ts}] 检测到 ZTP 界面！自动关闭 → {activity}")
            dismiss(serial)
            dismissed_count += 1
            time.sleep(1)  # 等界面关闭
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
