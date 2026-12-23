"""极速系统时间设置：adb shell cmd alarm set-time。

前提：设备 shell 拥有 android.permission.SET_TIME（Android 12+ 的
`cmd alarm set-time` 会检查该权限；Infinix/Android 17 实测可用）。
这比进设置页滚年/月/日/时/分快几个数量级，也不受设置页弹窗影响。

不支持的设备返回 False，由调用方回退到原来的设置界面滚轮。
"""
from __future__ import annotations

import datetime as dt
import re
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.devices.phone_ctl import Device


def _tz_from_offset(raw: str) -> dt.tzinfo | None:
    """把 date +%z 的 +0300 / +03:00 转成 timezone。"""
    m = re.match(r"([+-])(\d{2}):?(\d{2})", raw.strip())
    if not m:
        return None
    sign = 1 if m.group(1) == "+" else -1
    return dt.timezone(sign * dt.timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))


def device_timezone(dev: Device) -> dt.tzinfo:
    """优先用系统时区 ID，拿不到就按当前 UTC 偏移兜底。"""
    raw = dev.shell("getprop persist.sys.timezone").strip()
    if raw:
        try:
            return ZoneInfo(raw)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    raw = dev.shell("date '+%z'").strip()
    return _tz_from_offset(raw) or dt.timezone.utc


def epoch_ms_for(dev: Device, target: dt.date, hour: int, minute: int,
                 second: int = 0) -> int:
    """second 默认 0；需要「让 TimeTick 自然跨过某个整分」时传 20~40。

    规则引擎的 time ability 只认整分（如 10_00），而 `cmd alarm set-time`
    的跳变不会补发被跳过的那个 TimeTick —— 精确设到 09:59:00 会让 10:00
    这一格永远不被评估。设到 09:59:30 再等它自然走过去才行。
    """
    tz = device_timezone(dev)
    value = dt.datetime(target.year, target.month, target.day,
                        int(hour), int(minute), int(second), tzinfo=tz)
    return int(value.timestamp() * 1000)


_SUPPORT_CACHE: dict[str, bool] = {}


def supported(dev: Device) -> bool:
    """缓存 capability，避免每次设置都多一次 adb。"""
    key = dev.serial
    if key in _SUPPORT_CACHE:
        return _SUPPORT_CACHE[key]
    try:
        out = dev.shell("cmd alarm help")
        ok = "set-time" in out
    except Exception:
        ok = False
    _SUPPORT_CACHE[key] = ok
    return ok


def _read_clock(dev: Device) -> tuple[dt.date, int, int] | None:
    raw = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})", raw)
    if not m:
        return None
    return (dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
            int(m.group(4)), int(m.group(5)))


def set_datetime(dev: Device, target: dt.date, hour: int, minute: int,
                 log=None, second: int = 0, *, pulse: bool = True) -> bool:
    """直接设置系统日期/时间；成功返回 True。

    调用后保持 auto_time=0（与旧流程一致，卡片触发期间时间不会被网络覆盖）。
    失败（无权限/命令不存在/校验不一致）返回 False，由旧设置界面流程兜底。

    ⚠️ 关了 auto_time 之后必须由调用方在收尾时用 :func:`restore_auto_time`
    打开回去，否则这台设备的系统时间会一直停在假日期上，后面按真实日期算
    窗口的卡（航班/火车/节日）全部会落在错误的日期。
    """
    if not supported(dev):
        return False
    try:
        epoch = epoch_ms_for(dev, target, hour, minute, second)
        dev.shell("settings put global auto_time 0")
        # 先跳到前一天再跳回目标日：强制产生一次时间/日期变化广播。
        # 同一目标日期重复跑时，OEM 锁屏卡片可能复用上次的通知而不刷新；
        # 这一步只多两个几十毫秒的 shell 调用，可避免显示上一轮的旧卡片。
        if pulse:
            try:
                dev.shell(f"cmd alarm set-time {epoch - 86400000}")
                time.sleep(0.12)
            except Exception:
                pass
        out = dev.shell(f"cmd alarm set-time {epoch}")
        if any(x in out for x in ("Exception", "Error", "Permission denial", "SecurityException")):
            if log:
                log(f"直设时间失败：{out.strip()[:160]}")
            return False
        # 时钟在 adb 返回后可能还在同步广播，短暂轮询确认
        deadline = time.time() + 2.0
        while time.time() < deadline:
            cur = _read_clock(dev)
            if cur and cur[0] == target and cur[1] == int(hour) and cur[2] == int(minute):
                if log:
                    log(f"已直设系统时间：{target} {int(hour):02d}:{int(minute):02d}")
                return True
            time.sleep(0.15)
        cur = _read_clock(dev)
        if log:
            log(f"直设时间校验不一致：当前 {cur}，期望 {target} {int(hour):02d}:{int(minute):02d}")
        return False
    except Exception as exc:
        if log:
            log(f"直设时间异常，回退设置界面：{type(exc).__name__}: {exc}")
        return False


def read_clock_text(dev: Device) -> str:
    """把当前系统时钟读成 'YYYY-MM-DD HH:MM:SS'，读不到返回空串。"""
    try:
        raw = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    except Exception:
        return ""
    return raw if re.match(r"\d{4}-\d{2}-\d{2} ", raw) else ""


def read_auto_time(dev: Device) -> str:
    """读 auto_time（自动设置时间）开关：'0' / '1' / '' 读不到。"""
    try:
        return dev.shell("settings get global auto_time").strip()
    except Exception:
        return ""


def read_auto_time_zone(dev: Device) -> str:
    """读 auto_time_zone（自动设置时区）开关：'0' / '1' / '' 读不到。"""
    try:
        return dev.shell("settings get global auto_time_zone").strip()
    except Exception:
        return ""


def restore_auto_time(dev: Device, log=None) -> dict:
    """把「自动设置日期和时间 / 自动设置时区」两个开关恢复成开。

    为什么需要它
    ------------
    所有走 `set_datetime` 的卡都会先 `settings put global auto_time 0`，
    之后**从来不恢复**（见 set_datetime 的 docstring：设计上「卡片触发期间
    时间不会被网络覆盖」）。一旦跑过一次重要日卡，这台设备的系统时间就一直
    停在那个假日期上，且自动校时是关的 —— 紧接着跑航班/火车/节日这些按
    **真实日期**算窗口的卡，会全部落在错误的日期上，而且不报错、只是不出卡。

    停电卡那套还会额外把 `auto_time_zone` 关成 0（见
    scenario_power_outage._set_timezone），时区从此不再跟随网络 —— 它自己的
    finally 会还原，但中途被强杀/看门狗掐掉时就漏了，所以这里一并救回。

    恢复后联网的 NITZ 会自己把时间拉回正确值，所以这里只校验开关本身真的
    变成 1；时钟内容仅作展示（跳变有几秒延迟，不能拿它判定失败）。

    返回 {ok, before, after, clock, time_zone_before, time_zone_after}，
    供 /api/device/restore-time 直接回前端。
    """
    before = read_auto_time(dev)
    tz_before = read_auto_time_zone(dev)
    out: dict = {
        "ok": False, "before": before, "after": before, "clock": "",
        "time_zone_before": tz_before, "time_zone_after": tz_before,
    }
    # 只救「被关掉的」：读不到（''）时不动，免得把用户自己的设置写坏
    need_time = before != "1"
    need_tz = tz_before == "0"
    if not need_time and not need_tz:
        out["ok"] = True
        out["clock"] = read_clock_text(dev)
        if log:
            log("自动设置时间 / 时区本来就是开着的，无需恢复")
        return out
    ok_time = not need_time
    ok_tz = not need_tz
    try:
        if need_time:
            dev.shell("settings put global auto_time 1")
        if need_tz:
            dev.shell("settings put global auto_time_zone 1")
    except Exception as exc:
        if log:
            log(f"恢复自动设置时间失败：{type(exc).__name__}: {exc}")
        out["clock"] = read_clock_text(dev)
        return out
    # settings put 是异步落库的，短暂轮询确认（实测通常第一次就读到）
    deadline = time.time() + 2.0
    while time.time() < deadline:
        if need_time:
            out["after"] = read_auto_time(dev)
            ok_time = out["after"] == "1"
        if need_tz:
            out["time_zone_after"] = read_auto_time_zone(dev)
            ok_tz = out["time_zone_after"] != "0"
        if ok_time and ok_tz:
            break
        time.sleep(0.15)
    out["ok"] = ok_time and ok_tz
    out["clock"] = read_clock_text(dev)
    if log:
        if out["ok"]:
            log(f"已恢复自动校时（auto_time {before or '?'} → 1"
                + (f"，auto_time_zone {tz_before or '?'} → 1" if need_tz else "")
                + f"），当前系统时间 {out['clock'] or '未知'}，联网后会自动校时")
        else:
            log(f"恢复自动校时未完全生效：auto_time 读回 {out['after']!r}"
                + (f"，auto_time_zone 读回 {out['time_zone_after']!r}" if need_tz else "")
                + "，期望都是 '1'")
    return out
