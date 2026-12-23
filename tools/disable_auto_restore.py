"""一键关闭 Android 的「刷机后 OOBE 自动恢复」开关（TECNO / Infinix 等海外机型）。

背景
----
刷完机走开机引导、登录 Google 账号时，系统会从云端备份静默恢复应用和设置，
看起来就像「自动恢复到了之前的状态」。这个自动恢复由三块拼起来：

  1. Google Backup 框架的 `Auto-restore`（`bmgr autorestore`）——最关键；
  2. Google 的 OOBE 恢复应用 `com.google.android.apps.restore`；
  3. `com.google.android.partnersetup`（伴侣设置，也会在 OOBE 触发恢复）。

本脚本把这三块全部关掉，并关掉多设备查找（`multi_device_connection.allow_find`），
之后 **普通重启 / OTA 升级都不再自动恢复**。

边界（务必知道）
----------------
这些开关都写在 `/data` 分区。所以：

  * 普通重启 / OTA 升级  → 设置永久保留 ✅
  * 完整线刷（fastboot 刷机）/ 手动「恢复出厂设置」→ `/data` 被擦除，会丢 ⚠️

如果每次都是线刷，需要在刷机脚本末尾追加一行本脚本的执行，或刷不含
`com.google.android.apps.restore` 的镜像。

用法
----
    python tools/disable_auto_restore.py                 # 只处理当前 adb 第一台设备
    python tools/disable_auto_restore.py --serial 1647125633004405
    python tools/disable_auto_restore.py --all            # 处理所有已授权设备

幂等：重复执行无害，可放心刷机后重跑。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 脚本放在 tools/ 下，直接运行时 sys.path 里没有仓库根目录，先插进去，
# 才能 import 到 phone_ctl / adbutils。
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import adbutils  # noqa: E402

from app.devices.phone_ctl import Device  # noqa: E402


# 按「关得越干净越靠前」排序。每一步都容错：某台机器没装某个包/命令不支持时，
# 记一条警告继续跑后面的，不中断。
STEPS = [
    ("关闭 Google 备份自动恢复（最关键）", lambda d: d.shell("bmgr autorestore false")),
    ("关闭框架备份调度",                    lambda d: d.shell("bmgr scheduling false")),
    ("禁用 Backup Manager",                lambda d: d.shell("bmgr enable false")),
    ("写 secure.backup_enabled=0",         lambda d: d.shell("settings put secure backup_enabled 0")),
    ("写 secure.backup_auto_restore=0",    lambda d: d.shell("settings put secure backup_auto_restore 0")),
    ("禁用 Google OOBE 恢复应用",          lambda d: d.shell("pm disable-user --user 0 com.google.android.apps.restore")),
    ("禁用 Google 伴侣设置",               lambda d: d.shell("pm disable-user --user 0 com.google.android.partnersetup")),
    ("关闭多设备查找",                     lambda d: d.shell("settings put system multi_device_connection.allow_find 0")),
]


def _show_state(dev: Device) -> None:
    """打印这台设备当前的自动恢复相关状态（读操作，不改变任何东西）。"""
    def line(label: str, cmd: str) -> None:
        try:
            out = (dev.shell(cmd) or "").strip()
        except Exception as exc:  # noqa: BLE001
            out = f"<读不到: {exc}>"
        print(f"    {label:28s} {out}")

    print(f"  [{dev.serial}] 当前状态：")
    line("BackupManager/restore", "dumpsys backup 2>/dev/null | grep -iE 'Backup Manager is|Auto-restore|scheduling'")
    line("secure.backup_enabled", "settings get secure backup_enabled")
    line("secure.backup_auto_restore", "settings get secure backup_auto_restore")
    line("已禁用相关包", "pm list packages -d | grep -iE 'restore|partnersetup'")


def disable_one(serial: str) -> None:
    dev = Device(serial=serial)
    print(f"== 处理设备 {serial} ==")
    for label, fn in STEPS:
        try:
            out = (fn(dev) or "").strip()
            print(f"  [OK] {label}   {out[:80]}")
        except Exception as exc:  # noqa: BLE001
            print(f"  [WARN] {label} 失败（跳过）：{exc}")
    _show_state(dev)
    print()


def main() -> int:
    ap = argparse.ArgumentParser(description="关闭 Android 刷机后 OOBE 自动恢复开关")
    ap.add_argument("--serial", help="只处理这一台设备（serial）")
    ap.add_argument("--all", action="store_true", help="处理所有已授权设备")
    args = ap.parse_args()

    try:
        devices = adbutils.adb.device_list()
    except Exception as exc:  # noqa: BLE001
        print(f"读不到 adb 设备列表：{exc}", file=sys.stderr)
        return 2

    online = [d.serial for d in devices if d.get_state() == "device"]
    if not online:
        print("没有已授权（device 状态）的 adb 设备。请先插好并点「允许 USB 调试」。", file=sys.stderr)
        return 2

    if args.serial:
        if args.serial not in online:
            print(f"设备 {args.serial} 不在线。当前在线：{online}", file=sys.stderr)
            return 2
        targets = [args.serial]
    elif args.all:
        targets = online
    else:
        targets = [online[0]]

    for serial in targets:
        try:
            disable_one(serial)
        except Exception as exc:  # noqa: BLE001
            print(f"处理 {serial} 失败：{exc}", file=sys.stderr)
            return 1
    print(f"完成，共处理 {len(targets)} 台。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
