"""智能路况卡片（Smart Traffic / `AITIPS_Road_conditions`）触发场景。

对应 atomicbrain 规则 **10058**（`assets/rule/SMART_TRAFFIC.json`）：

  2   TimeSlotRangeAbility  `00_00_00~11_59_59`，`time_source=dismiss_latch`
                            （读「早间闹钟被关掉的时刻」，不是当前时间）
  22  DayCountAbility       每天 1 次（key = `YYYY-MM-DD-10058`）
  44  SmartTrafficLatch     智能路况触发锁必须为 true（`active_abilities`）
  45  AbnormalWeatherAbility 记忆里的当日异常天气类型 ∈ 白名单 [7, 10, 12, 15]

白名单语义（`SmartTrafficAbnormalWeatherType`，用户 m11067 给的命名）：
  7 暴雨 / 10 大雨 / 12 中雨 / 15 雷雨

触发方式只有真实链路一种（用户 m00002 / m00239）：调试页 MOCK 触发与
直投卡片两种方式已删除 —— mock 出的卡没有动效（安装包太旧），直投绕开
规则引擎不算真实链路；也不再下载那个老安装包。只保留下面这条：

**real**（真实链路）
  1. 检查天气模拟能力，按需选择并安装共享目录里的测试包
  2. 打开「天气」App（`com.rlk.weathers`），让天气快照进记忆
  3. 系统时间调到当天 12 点前
  4. `logcat | grep -Ei 'WeatherMemorySimulator|isAbnormalFromMemory|
     ingest normalized.*weather|SmartTrafficWeatherJudge'` 看注入情况
  5. 通过 DebugService 模拟当天异常天气
  6. 设一个「当前时间下一分钟」的闹钟，息屏等它响
  7. 响铃后关掉闹钟（这一步就是 ability 2 读的 dismiss_latch），解锁回桌面

优先复用现有包的 DebugService 或可写天气记忆。服务存在也不表示支持 simulate_weather_memory，
例如历史记录里有 unknown action_type；只有当前请求的写入证据通过后才设闹钟。
全程不安装 DemoHost、不直投卡片。

闹钟那一段仍然走真实链路：设「当前时间 + 1 分钟」的闹钟 → 息屏等它响 →
关掉闹钟（这一步就是 ability 2 读的 dismiss_latch）→ 解锁回桌面。
"""
from __future__ import annotations

import datetime as _dt
import json
import app.domain.locale_kit as locale_kit
import os
import re
import struct
import subprocess
import tempfile
import time
import zlib

import app.cards.card_probe as card_probe
from app.devices.phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

from app.devices.brain_packages import PACKAGE as ATOMIC_PACKAGE, ensure_installed
from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)
from app.scenarios.scenario_power_saving import (
    card_dispatched,
    match_card,
    screen_off_and_unlock,
    wait_card,
)


# ── 天气 ────────────────────────────────────────────────────────────────
WEATHER_PKG = "com.rlk.weathers"
WEATHER_LOG_TAGS = (
    "WeatherMemorySimulator",
    "isAbnormalFromMemory",
    "ingest normalized.*weather",
    "SmartTrafficWeatherJudge",
)
WEATHER_LOG_GREP = (
    "WeatherMemorySimulator|isAbnormalFromMemory|"
    "ingest normalized.*weather|SmartTrafficWeatherJudge"
)

# ── 天气 App 首次进入的引导（实测 X6766 / com.rlk.weathers）──────────────
# 1) 首次启动弹「欢迎使用天气」GDPR 协议页：
#      tv_title=欢迎使用天气 / os_auto_aj_left_btn=取消 / os_auto_aj_right_btn=同意
# 2) 点「同意」后弹系统定位精度页（GrantPermissionsActivity）：
#      permission_allow_foreground_only_button（更改为确切位置）
#      permission_allow_one_time_button（仅限这一次）
#      permission_deny_button（继续使用大致位置）
# 3) 之后进主页：tv_name=城市名 / tv_temperature / tv_desc_and_range / 7 天列表
WEATHER_TOUR_RIDS = ("os_auto_aj_right_btn",)          # 协议页「同意」
WEATHER_TOUR_TEXTS = ("同意", "Agree", "Accept", "موافق")
WEATHER_PERM_RIDS = (
    "permission_allow_foreground_only_button",   # 使用应用时允许 / 更改为确切位置
    "permission_allow_button",                   # 允许
    "permission_allow_one_time_button",          # 仅限这一次
    "permission_allow_all_button",
)
WEATHER_PERM_TEXTS = (
    "仅在使用中允许", "使用时允许", "允许", "始终允许", "更改为确切位置",
    "仅限这一次", "同意", "确定", "知道了", "我知道了", "开始使用",
    "While using the app", "Allow", "OK", "Got it", "موافق", "السماح",
)
WEATHER_REFRESH_RID = "layout_refresh"       # SwipeRefresh 容器，下拉即刷新
WEATHER_CITY_RID = "tv_name"                 # 主页城市名，判断是否真的进了主页

# ── 规则常量 ────────────────────────────────────────────────────────────
ABNORMAL_TYPE = 7                      # 7 = 暴雨 HEAVY_RAIN
ABNORMAL_WHITELIST = (7, 10, 12, 15)
RULE_ID = 10058

# ── 真实链路的固定时刻（当天 12 点前，确定性优先）─────────────────────────
REAL_HOUR = 11
REAL_MINUTE = 28
ALARM_LEAD_MIN = 1                     # 闹钟设在「当前时间 + 1 分钟」
ALARM_WAIT_SEC = 150                   # 下午设置后最多等多久闹钟响
OFF_SECONDS = 10
WAIT_CARD_SEC = 90

# ── 卡片文案（三语言）────────────────────────────────────────────────────
TRAFFIC_HINTS_ZH = ("智能路况", "大雨可能影响车费", "暴雨可能影响", "路况")
TRAFFIC_HINTS_EN = ("smart traffic", "traffic conditions", "heavy rain may affect",
                    "rain may affect the fare", "road conditions")
TRAFFIC_HINTS_AR = ("حركة المرور", "الطرق", "الأمطار", "حالة الطريق")

# 收口时翻轮播用的关键词：三语言拼成一条，顺序上把**最具体**的放前面
# （card_probe.match_any 按传入顺序试，先中「智能路况」就不会被泛词「路况」
# 抢先命中别的卡）。
TRAFFIC_KEYWORDS = (
    TRAFFIC_HINTS_ZH[0], TRAFFIC_HINTS_ZH[1], TRAFFIC_HINTS_ZH[2],
) + TRAFFIC_HINTS_EN + TRAFFIC_HINTS_AR + (TRAFFIC_HINTS_ZH[3],)

def _ensure_awake(dev: Device, r: Runner) -> None:
    """保证屏幕亮着且已解锁。

    设备灭屏后 `uiautomator dump` 会读不到控件树，所以先唤醒并解锁。
    """
    dev.stayon(True)
    if not dev.screen_on():
        dev.key(KEY_WAKEUP)
        _wait_screen_on(dev, True, timeout=4.0)
    if dev.locked():
        r.log("屏幕已锁，先解锁")
        _unlock_with_retries(dev, r, 3)
        time.sleep(0.6)


MMKV_REL = f"/data/user_de/0/{ATOMIC_PACKAGE}/files/mmkv"
MMKV_STATUS = f"{MMKV_REL}/memory_current_status"
MMKV_STATUS_CRC = f"{MMKV_STATUS}.crc"
MMKV_WEATHER_KEY = b"memory.current.status.weather"
TMP_DIR = "/data/local/tmp"

# 写进去的记忆要在「设备当前时间」之后一点点 —— App 每次启动都会自己重新
# 拉一次天气并追加一条 eventTime=现在 的记录，记忆是按 eventTime 比大小取
# 最新的，写「现在」必被它自己的那条盖掉（实测连写三遍自检都是 null）。
# 领先 1 小时够它刷几次；再大就不像真实时间了。
MEMORY_TIME_LEAD_MS = 60 * 60 * 1000

#  MMKV 天气记忆注入（real 路径的关键一步）
#
#  规则 45（AbnormalWeatherAbility）读的是 MMKV `memory_current_status`
#  里的 `memory.current.status.weather` 键，值是：
#    {"fields":{"kind":"SUCCESS","hasDays":"1"}, "eventTime":<ms>,
#     "source":"debug", "provider":"com.rlk.weathers",
#     "extra":"{\"kind\":\"SUCCESS\",\"weather\":{\"cityName\":...,\"days\":[
#        {\"date\":\"YYYY-MM-DD\",...,
#         \"currentAbnormalWeather\":{\"abnormalWeatherType\":<type>}}]}}"}
#
#  仅在当前包没有可用天气模拟命令且真实文件权限允许时使用。
#
#  MMKV 文件格式（实测反推，`memory_current_status` 8192 B）：
#    [u32 actualSize][u32 seed][ (varint keyLen)(key)
#                              (varint recordLen)(varint valLen)(val) ]*
#    剩下的补 \x00 到 8192。
#    recordLen = valLen + varint(valLen) 的字节数。
#  .crc 文件（4096 B）：
#    [u32 crc32(data[4:actualSize+4])] 并同步偏移 28 的有效长度。
# ══════════════════════════════════════════════════════════════════════


def _mmkv_read_varint(buf: bytes, i: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, i
        shift += 7


def _mmkv_write_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _mmkv_parse(raw: bytes) -> tuple[bytes, list[list[bytes]]]:
    """解析 MMKV 文件。返回 `(seed, [[key, value], ...])`。

    **记录之间夹着 0x00 对齐填充**（MMKV 删除/改写记录后不会压缩，留下空洞）。
    把这些 0x00 当记录读会读出 keyLen=0 的空记录，接着整条链就错位 ——
    这正是「写回后文件从 30KB 涨到 65KB、报装不下」的根因。所以循环开头
    先跳过连续的 0x00；keyLen=0 本身不是合法记录，看到就跳。
    """
    actual = 4 + struct.unpack_from("<I", raw, 0)[0]
    if actual > len(raw):
        return b"", []
    seed = raw[4:8]
    i = 8
    entries: list[list[bytes]] = []
    while i < actual:
        if raw[i] == 0:
            while i < actual and raw[i] == 0:
                i += 1
            continue
        try:
            key_len, i = _mmkv_read_varint(raw, i)
            if key_len == 0 or i + key_len > actual:
                break
            key = raw[i:i + key_len]
            i += key_len
            _record_len, i = _mmkv_read_varint(raw, i)
            val_len, i = _mmkv_read_varint(raw, i)
            if i + val_len > actual:
                break
            entries.append([key, raw[i:i + val_len]])
            i += val_len
        except IndexError:
            break
    return seed, entries


def _append_weather(raw, crc_raw, text):
    """追加天气记录，不重编码其他键。校验不通过时保持原文件不动。"""
    if len(raw) < 8 or len(crc_raw) < 32:
        raise UiError("天气记忆或校验文件不完整")
    size = struct.unpack_from("<I", raw)[0]
    if (size < 4 or size + 4 > len(raw)
            or struct.unpack_from("<I", crc_raw)[0] != zlib.crc32(raw[4:4 + size])):
        raise UiError("天气记忆校验不一致，停止写入")
    value = _mmkv_write_varint(len(text)) + text
    record = (_mmkv_write_varint(len(MMKV_WEATHER_KEY)) + MMKV_WEATHER_KEY
              + _mmkv_write_varint(len(value)) + value)
    body = raw[4:4 + size] + record
    cap = max(len(raw), ((len(body) + 4 + 4095) // 4096) * 4096)
    data = (struct.pack("<I", len(body)) + body).ljust(cap, b"\0")
    crc = bytearray(crc_raw)
    struct.pack_into("<I", crc, 0, zlib.crc32(body))
    struct.pack_into("<I", crc, 28, len(body))
    return data, bytes(crc)


def _mmkv_access(dev: Device) -> str:
    """root ADB 直接访问私有文件；普通 ADB 使用可调试包的 run-as。"""
    cached = getattr(dev, "_smart_traffic_mmkv_access", "")
    if cached:
        return cached
    if (dev.shell("id") or "").strip().startswith("uid=0("):
        access = "root"
    else:
        probe = subprocess.run(
            ["adb", "-s", dev.serial, "shell", "run-as", ATOMIC_PACKAGE, "id"],
            capture_output=True, text=True, timeout=15,
        )
        if probe.returncode != 0 or "uid=" not in probe.stdout:
            detail = (probe.stderr or probe.stdout).strip()[:160]
            raise UiError(
                f"无法读取 {ATOMIC_PACKAGE} 的天气记忆：设备没有 root ADB，"
                f"run-as 也不可用（{detail or '权限检查失败'}）。")
        access = "run-as"
    dev._smart_traffic_mmkv_access = access
    return access


def _run_as_cat(dev: Device, path: str) -> bytes:
    """按设备权限读取 App 私有文件的原始二进制。"""
    serial = getattr(dev, "serial", "")
    command = (["cat", path] if _mmkv_access(dev) == "root"
               else ["run-as", ATOMIC_PACKAGE, "cat", path])
    proc = subprocess.run(
        ["adb", "-s", serial, "exec-out", *command],
        capture_output=True, timeout=60,
    )
    if proc.returncode != 0:
        raise UiError(f"读取 {path} 失败：{proc.stderr.decode('utf-8', 'replace')[:180]}")
    return proc.stdout or b""


def _run_as_put_chain(dev: Device, items: list[tuple[str, bytes]]) -> None:
    """把多个二进制写进 App 私有目录 —— 关键是「先 push，再一条命令里 cp 完」。

    `run-as ... cat >` 不行（shell 重定向不受 run-as 保护，Permission denied），
    `run-as ... tee` 可以但 adb shell 的 stdin 会被截断。正确做法是
    `adb push` 到 /data/local/tmp，再 `run-as cp` 过去。

    **但 `adb push` 本身要花接近 1 秒**，而这台机器上 atomicbrain 被
    NotificationChannelService 拴着，`am force-stop` 之后一两秒就会被拉起来，
    新进程一启动就把内存里的旧 MMKV 状态刷回文件 —— push 与 cp 之间只要隔着
    一次 system() 就会被回刷。所以必须：**先把要写的文件全部 push 上去**，
    最后用**一条** shell 命令做完 `force-stop → cp → cp → force-stop`。
    """
    serial = getattr(dev, "serial", "")
    staged: list[tuple[str, str]] = []
    try:
        for idx, (path, data) in enumerate(items):
            fd, tmp = tempfile.mkstemp(prefix="mmkv_", suffix=".bin")
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            try:
                remote = f"{TMP_DIR}/_mmkv_stage_{idx}.bin"
                subprocess.run(["adb", "-s", serial, "push", tmp, remote],
                               capture_output=True, timeout=120, check=True)
                staged.append((path, remote))
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

        root = _mmkv_access(dev) == "root"
        parts = ["set -e", f"am force-stop {ATOMIC_PACKAGE}", "sleep 1"]
        for path, remote in staged:
            if root:
                # 只覆盖已有文件；cp 原地截断保留 app 用户和 SELinux 标签。
                parts.append(f"test -f {path}")
                parts.append(f"cp {remote} {path}")
            else:
                parts.append(f"run-as {ATOMIC_PACKAGE} cp {remote} {path}")
        # 写完立刻再停一次，把刚被拉起来的进程掐掉，断掉它回刷旧状态的路
        parts.append(f"am force-stop {ATOMIC_PACKAGE}")
        parts.append("echo MMKV_COPIED")
        cmd = " ; ".join(parts)
        if hasattr(dev, "shell_timeout"):
            out = dev.shell_timeout(cmd, timeout=60.0)
        else:
            out = dev.shell(cmd)
        if "MMKV_COPIED" not in (out or ""):
            raise UiError(f"写回 MMKV 失败：{(out or '').strip()[:200]}")
    finally:
        names = " ".join(remote for _, remote in staged)
        if names:
            subprocess.run(["adb", "-s", serial, "shell", "rm", "-f", *names.split()],
                           capture_output=True, timeout=30)


def device_now_ms(dev: Device) -> int:
    """用**设备自己的钟**取当前毫秒时间戳。

    这个不能图省事用 `time.time()`：场景会把设备时间拨到目标日（默认
    2026-11-11），而 PC 还是真实日期，两边能差好几天。记忆的取舍是按
    `eventTime` 比大小的，用 PC 的钟写进去的永远「更旧」，App 一转头就
    用自己那条真实天气覆盖 —— 这正是写了十几次、自检始终读不到的那条伤。
    """
    raw = (dev.shell("date +%s") or "").strip()
    m = re.search(r"(\d{9,})", raw)
    if not m:
        raise UiError(f"读不到设备时间戳（`date +%s` 返回 {raw!r}）")
    return int(m.group(1)) * 1000


def weather_memory_payload(target: _dt.date, abnormal_type: int,
                           event_time_ms: int | None = None,
                           city: str = "Debug City", locale: str = "zh") -> dict:
    """按天气 App 真实落地形状构造一条「当天异常天气」记忆。

    `event_time_ms` 必须是**设备**时钟（见 `device_now_ms`），不要用 PC 的。
    """
    names = {
        "zh": {7: "暴雨", 10: "大雨", 12: "中雨", 15: "雷雨"},
        "en": {7: "Heavy rain", 10: "Heavy rain", 12: "Moderate rain", 15: "Thunderstorm"},
        "ar": {7: "أمطار غزيرة", 10: "أمطار غزيرة", 12: "أمطار معتدلة", 15: "عاصفة رعدية"},
    }
    name_of = names.get(locale_kit.locale_family(locale), names["zh"])
    inner = {
        "kind": "SUCCESS",
        "weather": {
            "cityName": city,
            "days": [{
                "date": target.isoformat(),
                "weatherName": name_of.get(int(abnormal_type), "暴雨"),
                "minTemperature": 24,
                "maxTemperature": 29,
                "currentAbnormalWeather": {"abnormalWeatherType": int(abnormal_type)},
            }],
        },
    }
    return {
        "fields": {"kind": "SUCCESS", "hasDays": "1"},
        "eventTime": int(event_time_ms if event_time_ms is not None
                         else time.time() * 1000),
        "source": "debug",
        "provider": WEATHER_PKG,
        "extra": json.dumps(inner, ensure_ascii=False, separators=(",", ":")),
    }


def _weather_records(raw: bytes) -> list[bytes]:
    """从 MMKV 原始字节里取出所有 `memory.current.status.weather` 的值（按文件顺序）。"""
    _seed, entries = _mmkv_parse(raw)
    return [val for key, val in entries if key == MMKV_WEATHER_KEY]


def _use_forecast_temperatures(payload, raw, target):
    """只继承目标日预报的气温，天气名称和异常类型由用户选项决定。"""
    inner = json.loads(payload["extra"])
    day = inner["weather"]["days"][0]
    for rec in reversed(_weather_records(raw)):
        try:
            weather = json.loads(json.loads(rec)["extra"])["weather"]
            forecast = next(item for item in weather["days"] if item["date"] == target.isoformat())
            for key in ("minTemperature", "maxTemperature"):
                day[key] = forecast[key]
            inner["weather"]["cityName"] = weather.get("cityName", inner["weather"]["cityName"])
            payload["extra"] = json.dumps(inner, ensure_ascii=False, separators=(",", ":"))
            return
        except (KeyError, TypeError, ValueError, StopIteration):
            continue


def _quota_used(dev, target):
    """只读有效区内当天最后一条记录。无读取权限时由本轮规则日志判断。"""
    try:
        raw = _run_as_cat(dev, f"{MMKV_REL}/brain_SP")
    except (UiError, OSError, subprocess.SubprocessError):
        return None
    if len(raw) < 4:
        return None
    end = 4 + struct.unpack_from("<I", raw)[0]
    key = b"\x10" + f"{target.isoformat()}-{RULE_ID}".encode()
    pos = raw.rfind(key, 4, end)
    if end > len(raw) or pos < 0 or pos + len(key) >= end:
        return None
    count = raw[pos + len(key)]
    return bool(count) if count in (0, 1) else None


def _quota_rejected(log):
    """只认同进程、同线程中紧邻的日计数和规则拒绝。"""
    pending = {}
    for i, line in enumerate(log.splitlines()):
        m = re.match(r"\S+\s+\S+\s+(\d+)\s+(\d+)\s", line)
        if not m:
            continue
        thread = m.groups()
        if "DayCountAbility" in line:
            pending.pop(thread, None)
            if re.search(r"\bvalue=1\s+count=[1-9]\d*\b", line):
                pending[thread] = i
        if "ruleId=" in line:
            start = pending.pop(thread, None)
            if (start is not None and i - start <= 8 and "not match" in line
                    and re.search(r"\bruleId=10058\b", line)):
                return True
    return False


class TrafficQuotaFull(UiError):
    pass


def _freeze_weather_app(dev: Device, r: Runner) -> None:
    """冻住天气 App（`pm disable-user`）。

    不冻就会在注入之后的几秒内被它自己 re-ingest 一次真实天气盖掉
    （`source: com.rlk.weathers`、eventTime=现在）。
    `pm enable --user 0` 必须配对恢复，见 `_restore_weather_app`。
    """
    out = dev.shell(f"pm disable-user --user 0 {WEATHER_PKG}")
    r.log(f"冻结天气 App：{(out or '').strip()[:100]}")


def _restore_weather_app(dev: Device, r: Runner) -> None:
    """把冻住的天气 App 放回来，并恢复网络。任何异常都不能漏掉这一步。"""
    out = dev.shell(f"pm enable --user 0 {WEATHER_PKG}")
    r.log(f"恢复天气 App：{(out or '').strip()[:100]}")
    dev.shell("svc wifi enable")
    dev.shell("svc data enable")


def inject_weather_memory(dev: Device, r: Runner, target: _dt.date,
                          abnormal_type: int,
                          keep_frozen: bool = False) -> str:
    """仅写天气记忆，不删除缓存数据库或更改日计数。"""
    if int(abnormal_type) not in ABNORMAL_WHITELIST:
        raise UiError(f"异常天气类型 {abnormal_type} 不在 "
                      f"{list(ABNORMAL_WHITELIST)} 里")

    payload = weather_memory_payload(
        target, int(abnormal_type),
        event_time_ms=device_now_ms(dev) + MEMORY_TIME_LEAD_MS,
        locale=dev.shell("settings get system system_locales") or
               dev.shell("getprop persist.sys.locale"))

    # --- 条件 1、2：冻天气 App + 断网 ---
    _freeze_weather_app(dev, r)
    dev.shell("svc wifi disable")
    dev.shell("svc data disable")
    r.log("已断网（防止天气云在线回刷）")

    last_err = ""
    written = False
    try:
        for attempt in range(1, 4):
            # --- 条件 3：冻住 atomicbrain ---
            dev.shell(f"am force-stop {ATOMIC_PACKAGE}")
            time.sleep(0.6)
            out = dev.shell(f"pm disable-user --user 0 {ATOMIC_PACKAGE}")
            if "disabled-user" not in (out or ""):
                r.log(f"冻结 atomicbrain 输出：{(out or '').strip()[:120]}")
            time.sleep(1.2)

            try:
                raw = _run_as_cat(dev, MMKV_STATUS)
                if len(raw) < 16:
                    last_err = f"读不到 {MMKV_STATUS}（只有 {len(raw)} 字节）"
                    continue
                crc_raw = _run_as_cat(dev, MMKV_STATUS_CRC)

                _use_forecast_temperatures(payload, raw, target)
                text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
                new_raw, new_crc = _append_weather(raw, crc_raw, text)
                actual = struct.unpack_from("<I", new_raw)[0]
                items = [(MMKV_STATUS, new_raw), (MMKV_STATUS_CRC, new_crc)]
                _run_as_put_chain(dev, items)

                back = _run_as_cat(dev, MMKV_STATUS)
                # 注意别写成 b'"abnormalWeatherType"'：`extra` 是**字符串化的 JSON**，
                # 文件里存的是 `\"abnormalWeatherType\"`（带反斜杠）。
                if b"abnormalWeatherType" not in back:
                    last_err = "写回后没在文件里找到 abnormalWeatherType"
                    r.log(f"第 {attempt} 次写天气记忆没落住，重试：{last_err}")
                    continue
            finally:
                # 无论成败都要启用，否则后面闹钟/卡片全废
                dev.shell(f"pm enable --user 0 {ATOMIC_PACKAGE}")

            # --- 复查：App 起来后有没有追加新记录把我们盖掉 ---
            time.sleep(3.0)
            back = _run_as_cat(dev, MMKV_STATUS)
            if _weather_records(back)[-1:] == [text]:
                day = json.loads(payload["extra"])["weather"]["days"][0]
                r.log(f"已核对天气记忆：{day['date']} {day['weatherName']}（{abnormal_type}）")
                r.ok(f"已把天气记忆写成 {target.isoformat()} "
                     f"abnormalWeatherType={int(abnormal_type)}"
                     f"（MMKV {len(raw)} 字节，写入后 {actual} 字节有效"
                     + (f"，第 {attempt} 次写成" if attempt > 1 else "") + "）")
                written = True
                break

            recs = _weather_records(back)
            last_err = (f"App 重启后又在末尾追加了 {len(recs)} 条天气记忆，"
                        f"最后一条不是我们写的")
            r.log(f"第 {attempt} 次写天气记忆被回刷，重试：{last_err}")
    finally:
        # 条件 1、2 一定要还原：天气 App 冻着、网络断着，后面闹钟响了解锁
        # 到桌面也不会出卡（天气云拉不到，天气卡全废）。
        #
        # 例外：`keep_frozen=True` 时**先不还原**。原因（真机实测）：
        # MMKV 是「同一 key 后写赢」，App 一旦拿到网络+天气 App 可用，就会
        # 在重启后 10~20 秒内追加一条 `source=com.rlk.weathers` 的记录，把我们
        # 写的 `source=debug` 那条直接盖掉（eventTime 领先也没用，位置靠后才算数）。
        # 所以 real 路径要一直冻到「闹钟 dismiss 完、规则评完」再还原。
        if keep_frozen:
            r.log("天气 App 与网络保持冻结（等规则评完再还原，否则会被天气云回刷盖掉）")
        else:
            _restore_weather_app(dev, r)

    if not written:
        raise UiError(f"天气记忆写不进去：{last_err}")
    return text.decode("utf-8")


def unfreeze_atomic(dev: Device, r: Runner) -> None:
    """把 `inject_weather_memory` 临时禁用掉的 App 恢复回来。

    必须在写完之后（哪怕写失败）调用，否则后续所有卡片都别想触发 ——
    这也是把它单独拆成公开函数、由 run_real 的 finally 兜底调用的原因。
    """
    out = dev.shell(f"pm enable --user 0 {ATOMIC_PACKAGE}")
    if "new state: enabled" in (out or ""):
        r.log(f"已恢复 {ATOMIC_PACKAGE}：{out.strip()[:80]}")
    else:
        r.log(f"恢复 {ATOMIC_PACKAGE} 的输出：{(out or '').strip()[:120]}")


def _ensure_network(dev: Device, r: Runner) -> None:
    """智能路况卡要联网（天气快照来自天气云），但**不要求改时区/国家**。

    规则 10058 的四条 ability（2 时间窗 / 22 每日额度 / 44 路况 latch /
    45 异常天气）里没有任何国家或时区约束，所以这里只保证网络通，
    不动 `persist.sys.timezone` —— 停电卡那套 `Africa/Nairobi + KE` 是它自己的
    需要，跟这张卡无关，硬套会把设备时区搞乱、还会让时间窗错位。
    """
    r.step("确认设备联网（天气快照要走天气云）")
    _ensure_awake(dev, r)
    dev.shell("svc wifi enable")
    dev.shell("svc data enable")
    online = False
    for _ in range(12):
        r.check()
        out = dev.shell("ping -c 1 -W 1 8.8.8.8")
        if "1 received" in out or "1 packets received" in out:
            online = True
            break
        time.sleep(1)
    if not online:
        raise UiError(
            "设备没有网络，智能路况卡要先从天气云拿到天气快照才能评价异常天气。"
            "请先把手机的 Wi-Fi 连上（`cmd wifi status` 看是否已连接）。")
    r.ok("联网正常")


# ══════════════════════════════════════════════════════════════════════════
# 天气记忆注入
# ══════════════════════════════════════════════════════════════════════════
def _weather_home_ready(nodes: list) -> bool:
    """天气主页是否已经加载出来（城市名 + 下拉刷新容器都在）。"""
    city = any((n.short_id or "") == WEATHER_CITY_RID and (n.text or "").strip()
               for n in nodes)
    refresh = any((n.short_id or "") == WEATHER_REFRESH_RID for n in nodes)
    return city and refresh


def _dismiss_weather_blockers(dev: Device, r: Runner, nodes: list) -> bool:
    """点掉天气 App 的 GDPR 协议页 / 系统权限弹窗，点过返回 True。

    两种都按 rid 优先、文案兜底：文案随系统语言变，rid 是稳定的。
    """
    for rid in WEATHER_TOUR_RIDS + WEATHER_PERM_RIDS:
        for n in nodes:
            if (n.short_id or "") == rid:
                r.log(f"天气 App 有弹窗，按 rid 点「{(n.text or rid).strip()[:20]}」")
                dev.tap_node(n)
                time.sleep(2.0)
                return True
    for n in nodes:
        txt = (n.text or "").strip()
        if txt in WEATHER_TOUR_TEXTS or txt in WEATHER_PERM_TEXTS:
            r.log(f"天气 App 有弹窗，按文案点「{txt[:20]}」")
            dev.tap_node(n)
            time.sleep(2.0)
            return True
    return False


def refresh_weather(dev: Device, r: Runner) -> bool:
    """在天气主页下拉刷新一次，让天气云重新拉数据、写一条新的 WEATHER 记忆。"""
    node = dev.find_opt(rid=WEATHER_REFRESH_RID)
    if node is None:
        r.log("没找到下拉刷新容器，跳过刷新")
        return False
    w, h = dev.screen_size()
    # 从列表上沿往下拉，SwipeRefresh 需要拉够距离才会触发
    x = node.center[0]
    y1 = max(node.bounds[1] + int(h * 0.12), int(h * 0.22))
    y2 = min(y1 + int(h * 0.42), int(h * 0.82))
    r.log(f"下拉刷新天气：({x},{y1}) → ({x},{y2})")
    dev.swipe(x, y1, x, y2, 420)
    time.sleep(1.5)
    # 刷新后等骨架屏/动画结束
    deadline = time.time() + 8.0
    while time.time() < deadline:
        if dev.find_opt(rid=WEATHER_CITY_RID) is not None:
            break
        time.sleep(1.0)
    time.sleep(2.0)
    r.ok("已下拉刷新一次")
    return True


def open_weather_app(dev: Device, r: Runner) -> None:
    """打开系统「天气」App，走完首次引导，再下拉刷新一次。

    实测（X6766 / com.rlk.weathers，清过数据后）首次进入有三道门：
    GDPR 协议页 → 系统定位精度页 → 主页。不点掉就永远停在弹窗上，
    天气云一次都不会请求，WEATHER 记忆也就不会更新。
    """
    r.step("打开「天气」App 并下拉刷新一次")
    # 先把屏幕弄亮、解锁、回桌面：锁屏/通知栏状态下 `monkey` 拉不起来，
    # 焦点会一直停在 NotificationShade（实测），后面所有 dump 都读不到天气主页。
    dev.stayon(True)
    if not dev.screen_on():
        dev.key(KEY_WAKEUP)
        _wait_screen_on(dev, True, timeout=4.0)
    if dev.locked():
        _unlock_with_retries(dev, r, 3)
        time.sleep(0.6)
    if "launcher" not in (dev.focus() or "").lower():
        dev.key(KEY_HOME)
        time.sleep(1.0)
        if dev.locked():                      # 刚才那次 HOME 可能又落回锁屏
            _unlock_with_retries(dev, r, 3)
            dev.key(KEY_HOME)
            time.sleep(0.8)
    r.log(f"启动前焦点：{dev.focus()}")

    out = dev.shell(f"monkey -p {WEATHER_PKG} -c android.intent.category.LAUNCHER 1")
    if "Error" in out or "No activities found" in out:
        raise UiError(
            f"打不开天气 App（{WEATHER_PKG}）：{out.strip()[:200]}。"
            "这台设备可能没装天气 App，只能改用 mock 触发方式。")
    time.sleep(3.0)
    r.log(f"当前窗口：{dev.focus()}")

    # 最多 8 轮：点掉协议页 / 权限页，直到主页真的出来
    for i in range(1, 9):
        nodes = dev.dump()
        if _weather_home_ready(nodes):
            r.ok(f"天气主页已就绪（第 {i} 轮，城市 "
                 f"{next((n.text for n in nodes if (n.short_id or '') == WEATHER_CITY_RID and n.text), '?')}）")
            break
        if not _dismiss_weather_blockers(dev, r, nodes):
            r.log(f"第 {i} 轮：主页还没好也没弹窗，再等一下（focus={dev.focus()}）")
            time.sleep(2.5)
        else:
            time.sleep(1.0)
    else:
        r.log("8 轮之后仍没确认天气主页就绪，继续往下走，不阻塞")

    refresh_weather(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.8)


def weather_logs(dev: Device) -> list[str]:
    """执行用户给的那条 logcat grep，返回命中的行。"""
    out = dev.shell(f'logcat -d | grep -Ei "{WEATHER_LOG_GREP}"')
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


# ══════════════════════════════════════════════════════════════════════════
# 闹钟：设 → 等响 → 关掉（关掉那一刻就是 ability 2 读的 dismiss_latch）
# ══════════════════════════════════════════════════════════════════════════
def device_clock(dev: Device) -> tuple[int, int]:
    """读设备当前时分（`date +%H:%M` 永远是 ASCII，不受阿拉伯语数字影响）。"""
    raw = dev.shell("date '+%H:%M'").strip()
    m = re.search(r"(\d{1,2}):(\d{2})", raw)
    if not m:
        raise UiError(f"读不到设备当前时间（date 返回 {raw!r}）")
    return int(m.group(1)), int(m.group(2))


def set_one_shot_alarm(dev: Device, r: Runner, hour: int, minute: int) -> str:
    """设一个「末闹」并让它响一次。

    **必须是重复闹钟（带 DAYS）**，不能是一次性闹钟 —— 实测一次性闹钟响过就从
    列表里消失，`SmartTrafficDismissCoordinator` 收到 dismiss 后打
    `onAlarmListData: dismissed alarm not in list ... alarmCount=2`，
    `isLastMorningAlarmDismissed` 判不出来，ability 44 不满足。
    带 DAYS 的闹钟响完会顺延到明天、仍留在列表里，dismiss 时就能被找到，
    日志里就是 `isLastMorningAlarmDismissed=true` → `MorningDismissLatch: arm`。

    响完、卡片确认之后调 `clear_alarm` 删掉，不把闹钟留在设备上。
    """
    r.step(f"设置末闹 {hour:02d}:{minute:02d}（重复闹钟，响完会顺延）")
    cmd = (
        "am start -a android.intent.action.SET_ALARM"
        f" --ei android.intent.extra.alarm.HOUR {hour}"
        f" --ei android.intent.extra.alarm.MINUTES {minute}"
        " --ez android.intent.extra.alarm.SKIP_UI true"
        " --eia android.intent.extra.alarm.DAYS 1,2,3,4,5,6,7"
        " -p com.transsion.deskclock"
    )
    dev.shell("logcat -c")
    out = dev.shell(cmd)
    if "Error" in out or "Exception" in out:
        raise UiError(f"创建闹钟失败：{out.strip()[:300]}")

    pat = re.compile(
        r"addAlarm:\s*status=(\d+).*?enabled=(\w+).*?"
        r"hour=(\d+),\s*minutes=(\d+)", re.S)
    deadline = time.time() + 12.0
    while time.time() < deadline:
        time.sleep(1.0)
        log = dev.shell("logcat -d -s TAG_GeminiFuncHelper")
        for m in pat.finditer(log):
            if (int(m.group(3)), int(m.group(4))) == (hour, minute) \
                    and m.group(2).lower() == "true":
                r.ok(f"闹钟已创建 {hour:02d}:{minute:02d}")
                return f"{hour:02d}:{minute:02d}"
    raise UiError(
        f"闹钟设置后时钟 App 没有确认创建 {hour:02d}:{minute:02d}"
        "（logcat 里没有 addAlarm status=1）")


DESKCLOCK_PKG = "com.transsion.deskclock"

_ALARM_FOCUS_HINTS = ("deskclock", "alarm", "AlertActivity",
                      "com.transsion.deskclock")
_ALARM_DISMISS_TEXT = (
    "停止", "关闭", "结束", "关掉", "停止闹钟",
    "Dismiss", "Stop", "Stop alarm", "Turn off",
    "إيقاف", "إيقاف المنبه", "إغلاق", "إلغاء",
)
_ALARM_DISMISS_RIDS = (
    "alarm_dismiss", "alarm_alert_dismiss", "btn_dismiss",
    "alarm_stop", "btn_stop", "stop", "dismiss",
)


def wait_alarm_ring(dev: Device, r: Runner, max_wait: int = ALARM_WAIT_SEC) -> bool:
    """息屏等闹钟响：屏幕自己亮起来且焦点落到时钟 App 就算响了。"""
    r.step(f"息屏等闹钟响（最多 {max_wait} 秒）")
    dev.stayon(False)
    dev.key(223)                                    # KEYCODE_SLEEP
    _wait_screen_on(dev, False, timeout=4.0)
    r.log("屏幕已灭，等闹钟")

    start = time.time()
    while time.time() - start < max_wait:
        r.check()
        left = int(max_wait - (time.time() - start))
        if int(time.time() - start) % 5 == 0:
            r.tick(left)
        time.sleep(1.0)
        if not dev.screen_on():
            continue
        focus = dev.focus()
        if any(h.lower() in focus.lower() for h in _ALARM_FOCUS_HINTS):
            r.ok(f"闹钟响了，当前窗口 {focus}")
            return True
        r.log(f"屏幕亮了但焦点在 {focus}，继续等")

    r.log(f"{max_wait} 秒内没等到闹钟响")
    dev.stayon(True)
    return False


def dismiss_alarm(dev: Device, r: Runner) -> None:
    """关掉正在响的闹钟 —— 只有「上滑关闭」才算真正的 dismiss。

    **这一步是整条 real 链路的关键**（实测对比）：

    - 按返回键 / 点「10 分钟后提醒」都不算 dismiss：`SmartTrafficDismissCoordinator`
      打 `onAlarmListData: dismissed alarm not in list`，`MorningDismissLatch` 不 arm，
      ability 44 永远不满足，规则 10058 恒 `not match:sb=2,22,44,45`。
    - 在响铃页**从底部往上滑**（界面提示「上滑关闭」）才会走真正的 DISMISS_ALARM：
      日志立刻出现
      `onAlarmListData: isLastMorningAlarmDismissed=true dismissAlarmId=N`
      → `MorningDismissLatch: arm: dismissTime=<ms>`
      → `onAlarmListData: trigger SMART_TRAFFIC rule`。

    所以这里**先上滑**，滑完校验 focus 已经离开响铃页；只有在滑不动时才退回
    找按钮/按返回键，并把「可能没真正 dismiss」写进日志以便排查。
    """
    r.step("关闭闹钟（上滑关闭，写入 dismiss_latch）")
    w, h = dev.screen_size()

    # 1) 主路径：上滑关闭（响铃页底部有「上滑关闭」提示）
    for attempt in range(1, 4):
        dev.swipe(w // 2, int(h * 0.93), w // 2, int(h * 0.35), 300)
        time.sleep(2.6)
        focus = dev.focus()
        if "larm" not in focus and "deskclock" not in focus.lower():
            r.ok(f"已上滑关闭闹钟（第 {attempt} 次上滑后焦点是 {focus or '未知'}）")
            return
        r.log(f"上滑第 {attempt} 次后仍在响铃页（{focus}），再试一次")

    # 2) 兜底：找停止按钮
    nodes = []
    try:
        nodes = dev.dump()
    except UiError:
        pass
    for text in _ALARM_DISMISS_TEXT:
        for n in nodes:
            value = (n.text or n.desc or "").strip()
            if value == text:
                dev.tap_node(n, 0.8)
                time.sleep(1.2)
                r.log(f"上滑没能关掉，改点「{value}」——这不算真正的 dismiss，"
                      "ability 44 可能还是不满足")
                return
    # 3) 最后兜底：返回键
    r.log("上滑和按钮都没成功，按返回键静音（注意：这不写入 dismiss_latch）")
    dev.key(4)
    time.sleep(1.2)
    dev.key(4)
    time.sleep(1.0)


# ══════════════════════════════════════════════════════════════════════════
# 回桌面 + 出卡
# ══════════════════════════════════════════════════════════════════════════
def back_to_desktop(dev: Device, r: Runner, unlock_retries: int = 3) -> None:
    """唤醒 + 上滑解锁 + HOME。"""
    r.step("唤醒解锁并回到桌面")
    dev.stayon(True)
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=4.0)
    time.sleep(0.6)
    if dev.locked():
        _unlock_with_retries(dev, r, unlock_retries)
    dev.key(KEY_HOME)
    time.sleep(0.9)
    focus = dev.focus()
    if "launcher" not in focus.lower():
        r.log(f"按 HOME 后焦点仍在 {focus}，再按一次")
        dev.key(KEY_HOME)
        time.sleep(0.9)
        focus = dev.focus()
    if "launcher" not in focus.lower():
        raise UiError(f"按 HOME 后没回到桌面，当前窗口 {focus!r}")
    r.ok(focus)


# ══════════════════════════════════════════════════════════════════════════
# 真实链路（唯一触发方式；直投卡片 / 调试页 MOCK 已删除，用户 m00239）
# ══════════════════════════════════════════════════════════════════════════
def traffic_card_dispatched(dev: Device) -> str | None:
    """logcat 兜底：智能路况卡是不是已经触发/曝光了。

    这张卡的优先级（809000）低于早安卡（992000），高峰时段经常被挤到
    轮播索引 3，桌面**第一屏的控件树里根本看不到**（实测 `SuggestionServiceCard
    [...Road_conditions...] onHide mIsShow:true, index:3`），但卡确实出了。
    `card_dispatched`（power_saving 里那个）只认 `tvTitle`，对这张卡不适用。
    """
    raw = dev.shell(
        "logcat -d -s TpkServiceCard:I LauncherPreAnalytics:I "
        "SuggestionServiceCard:I | "
        "grep -E 'AITIPS_Road_conditions' | tail -8"
    ) or ""
    for line in raw.splitlines():
        if "onCardTrigger" in line or "onCardExposed" in line or "Aitips_Trigger" in line:
            return line.strip()[:180]
    return None


def wait_traffic_card(dev: Device, r: Runner, wait_sec: int) -> str | None:
    """等智能路况卡：先看桌面控件树，看不到就查 logcat 是否已触发/曝光。"""
    r.step("等待智能路况卡片出现")
    start = time.time()
    while time.time() - start < wait_sec:
        r.check()
        elapsed = int(time.time() - start)
        try:
            nodes = dev.dump()
        except UiError:
            time.sleep(2.0)
            continue
        found = match_card(nodes, TRAFFIC_HINTS_ZH, TRAFFIC_HINTS_EN, TRAFFIC_HINTS_AR)
        if found:
            r.log(f"第 {elapsed} 秒在桌面命中：「{found}」，控件 {len(nodes)} 个")
            r.shot("智能路况卡片")
            return found
        if elapsed >= 5:
            dispatched = traffic_card_dispatched(dev)
            if dispatched:
                r.log(f"第 {elapsed} 秒卡片已触发（被更高的卡挤到轮播后面，"
                      f"第一屏暂时看不到）：{dispatched}")
                r.shot("智能路况卡片")
                return "已触发（logcat 命中，稍后翻轮播定位）"
        if elapsed and elapsed % 10 == 0:
            r.log(f"第 {elapsed} 秒还没有智能路况卡片（控件 {len(nodes)} 个）")
        time.sleep(2.0)
    r.shot("智能路况卡片（超时）")
    return None


def memory_verdict(dev: Device) -> tuple[bool | None, str]:
    """只从 logcat 判断「异常天气是否已经进记忆」。

    用户要求 real 路径不许打开 test brain 软件，所以不能用调试页的
    「查看智能路况前置条件自检」按钮，只能读判定器自己打的日志：
        TAB.SmartTrafficWeatherJudge: isAbnormalFromMemory: today=... abnormalWeatherType=7 match=true

    返回值三态：`True` 判定通过、`False` 判定没通过、`None` 日志里根本没有
    判定器输出（`SmartTrafficWeatherJudge` 只在有事件时才打日志，刚写完记忆
    没有事件时就是空的 —— 这种情况不能当成失败，真正的兜底是
    `inject_weather_memory` 里对 MMKV 的读回校验）。
    """
    raw = dev.shell(
        "logcat -d -s SmartTrafficWeatherJudge:D TAB.SmartTrafficWeatherJudge:D "
        "TAB.WeatherIntent:D WeatherMemorySimulator:D | "
        "grep -Ei 'isAbnormalFromMemory|abnormalWeatherType' | tail -20"
    ) or ""
    if "isAbnormalFromMemory" not in raw:
        return None, raw.strip()
    hit = re.search(r"abnormalWeatherType=(-?\d+|null)", raw)
    ok = bool(re.search(r"isAbnormalFromMemory:\s*.*match=true", raw)) and (
        hit is not None and hit.group(1) not in ("null", "-1")
    )
    return ok, raw.strip()


def _arm_alarm_and_wait(dev: Device, r: Runner, *, wait_sec: int,
                        alarm_wait: int) -> tuple[str, bool, str | None]:
    """设「当前时间 + 1 分钟」闹钟 → 息屏等响 → 关闹钟 → 解锁 → 等卡。

    返回闹钟时间、响铃状态和命中的卡片。明确满额时交由上层决定是否换日。
    """
    # 必须读**设备此刻**的时间，不能拿最开始设的 hour:minute 去加 ——
    # 中间开了天气 App、调了系统时间，早就过了好几分钟，
    # 按旧值算会落回过去，时钟会把它排到明天，这次就白等了。
    now_h, now_m = device_clock(dev)
    alarm_h, alarm_m = now_h, now_m + ALARM_LEAD_MIN
    if alarm_m >= 60:
        alarm_h, alarm_m = alarm_h + 1, alarm_m - 60
    if alarm_h > 11:
        r.log(f"警告：设备时间已经走到 {now_h:02d}:{now_m:02d}，"
              f"闹钟会落在 {alarm_h:02d}:{alarm_m:02d}，"
              "超过规则 2 的 00:00~11:59 时间窗，这次大概率出不了卡")
    alarm_at = set_one_shot_alarm(dev, r, alarm_h, alarm_m)
    r.log(f"设备当前 {now_h:02d}:{now_m:02d}，闹钟设在 {alarm_at}")

    dev.key(KEY_HOME)
    time.sleep(0.8)
    since = dev.shell("date +%s.%3N").strip()
    rang = wait_alarm_ring(dev, r, alarm_wait)
    if rang:
        dismiss_alarm(dev, r)
    else:
        r.log("没等到闹钟响，dismiss_latch 可能不会被写入，先继续看卡片")

    back_to_desktop(dev, r)
    if rang and re.fullmatch(r"\d+\.\d{3}", since):
        logs = dev.shell(f"logcat -d -v threadtime -T {since} | grep -E 'DayCountAbility|ruleId='")
        if _quota_rejected(logs) and not traffic_card_dispatched(dev):
            raise TrafficQuotaFull("规则 10058 当天额度已满")
    return alarm_at, rang, wait_traffic_card(dev, r, int(wait_sec))


DEBUG_SERVICE = f"{ATOMIC_PACKAGE}/.debug.DebugService"


def _writable_weather(dev):
    """只读检查已安装包。每次换包后重新验证 run-as 和文件权限。"""
    dev._smart_traffic_mmkv_access = ""
    try:
        prefix = "" if _mmkv_access(dev) == "root" else f"run-as {ATOMIC_PACKAGE} "
        for path in (MMKV_STATUS, MMKV_STATUS_CRC):
            if dev.shell(f"{prefix}test -r {path} && {prefix}test -w {path} && echo READY").strip() != "READY":
                return False
        return True
    except (UiError, OSError, subprocess.SubprocessError):
        return False


def weather_access(dev: Device, r: Runner) -> str:
    """先复用现有包。兼有两条路径时优先用官方天气模拟服务。"""
    dev._smart_traffic_mmkv_access = ""
    selected = False

    def probe(device):
        nonlocal selected
        selected = _writable_weather(device)
        return selected

    dev._traffic_apk = ensure_installed(dev, r, "traffic", memory_probe=probe)
    if selected:
        r.log("使用可写天气记忆，同步天气名称和异常类型，保留真实频控")
        return "mmkv"
    r.log("使用天气模拟服务，只修改异常类型，卡面天气名称和温度可能沿用原预报")
    return "service"


class UnsupportedWeather(UiError):
    pass


def _simulate_weather(dev: Device, abnormal_type: int) -> str:
    """只发天气事件，不能把系统的 Starting service 回显当作写入成功。"""
    if abnormal_type not in ABNORMAL_WHITELIST:
        raise UiError("不支持的异常天气类型")
    day = device_date(dev).isoformat()
    since = dev.shell("date +%s.%3N").strip()
    if not re.fullmatch(r"\d+\.\d{3}", since):
        raise UiError("无法获取设备日志起点")
    command = (
        f"am startservice -n {DEBUG_SERVICE} -a brain.intent.action.DISPATCH_EVENT "
        f"--es action_type simulate_weather_memory --es target_date {day} "
        f"--ei abnormal_type {abnormal_type}")
    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        reply = dev.shell(command)
        if "app is in background" not in reply.lower():
            break
    if re.search(r"error:|exception|permission denial|not found|not allowed", reply, re.I):
        raise UiError("天气模拟服务启动失败：" + reply.strip()[-240:])
    for _ in range(6):
        time.sleep(0.5)
        lines = dev.shell(f"logcat -d -T {since} | grep -Ei 'WeatherMemorySimulator|SmartTrafficWeatherJudge|simulate_weather_memory'")
        for line in reversed(lines.splitlines()):
            if re.search(r"unknown action_type.*simulate_weather_memory", line, re.I):
                raise UnsupportedWeather("当前 DebugService 不支持 simulate_weather_memory")
            result = re.search(
                rf"RuleMockDebugBridge:\s*simulate_weather_memory:\s*date={day}\s+type={abnormal_type}\s+ok=(true|false)\b", line)
            if result:
                if result[1] == "true":
                    return day
                if "empty weather json" in lines:
                    raise UiError("天气快照为空，请打开天气 App 选择城市并下拉刷新后重试。")
                raise UiError("天气模拟服务返回 ok=false，未设闹钟。")
            if day not in line or not re.search(r"WeatherMemorySimulator:|SmartTrafficWeatherJudge:", line):
                continue
            if not re.search(rf'abnormal(?:WeatherType|_type|Type)[" ]*[:=] *"?{abnormal_type}\b', line, re.I):
                continue
            if re.search(r"error|fail|false|denied", line, re.I):
                continue
            if re.search(r"match=true|success|written|saved|写入成功", line, re.I):
                return day
    raise UiError("已发天气模拟命令，但新日志未确认当天指定异常值写入，未设闹钟。")


def run_real(dev: Device, r: Runner, *,
             abnormal_type: int = ABNORMAL_TYPE,
             wait_sec: int = WAIT_CARD_SEC,
             alarm_wait: int = ALARM_WAIT_SEC,
             hour: int = REAL_HOUR, minute: int = REAL_MINUTE,
             access: str | None = None) -> dict:
    access = access or weather_access(dev, r)
    initial = device_date(dev)
    target = initial
    while True:
        r.check()
        shift = (target - initial).days
        try:
            if _quota_used(dev, target):
                raise TrafficQuotaFull(f"{target} 规则 10058 当日额度已用完（1/1）")
            r.check()
            if shift:
                r.log(f"已跳过 {shift} 个满额日期，切换到 {target} 尝试触发")
            out = _run_day(dev, r, target, abnormal_type, wait_sec, alarm_wait, hour, minute, access)
            out.update(retried=bool(shift), shifted=shift, shift_unit="day")
            return out
        except TrafficQuotaFull as exc:
            target += _dt.timedelta(days=1)
            r.log(f"{exc}，保留真实频控，继续检查 {target}")


def _run_day(dev, r, target, abnormal_type, wait_sec, alarm_wait, hour, minute, access):
    """real（真实）路径 —— 正常链路全程不打开 test brain 软件。

    1) 检查天气模拟能力，缺少时从共享目录选择测试包
    2) 打开天气 App（GDPR 授权 + 定位授权 + 下拉刷新），让它 ingest 一次快照
    3) 系统时间调到当天 12 点前
    4) `logcat | grep -Ei 'WeatherMemorySimulator|isAbnormalFromMemory|
       ingest normalized.*weather|SmartTrafficWeatherJudge'` 看注入情况
    5) 把「当天 abnormalWeatherType=<abnormal_type>」直接写进 App 的天气记忆。
       通过天气模拟服务或 MMKV 构造输入，不直投卡片。
    6) 设「当前时间 + 1 分钟」闹钟 → 息屏等它响 → 关闹钟（写 dismiss_latch）
       → 解锁回桌面 → 出卡

    """
    r.log(f"天气记忆通道：{access}")
    _ensure_network(dev, r)

    r.log(f"目标日期 {target.isoformat()}，异常天气类型 {int(abnormal_type)}")

    if access == "service":
        open_weather_app(dev, r)
        set_system_datetime(dev, r, target, int(hour), int(minute))
        if device_date(dev) != target:
            raise UiError(f"设备未切换到 {target}，停止模拟天气")
        r.step("通过 DebugService 模拟当天异常天气")
        rejected = set()
        while True:
            try:
                day = _simulate_weather(dev, int(abnormal_type))
                break
            except UnsupportedWeather:
                if _writable_weather(dev):
                    r.log("服务未实现天气命令，先复用当前包的可写天气记忆")
                    return _run_day(dev, r, target, abnormal_type, wait_sec, alarm_wait, hour, minute, "mmkv")
                rejected.add(dev._traffic_apk)
                r.log("设备明确拒绝天气命令，尝试其他测试包")
                dev._traffic_apk = ensure_installed(dev, r, "traffic", exclude=rejected)
        r.ok(f"已确认天气模拟结果：{day}，类型 {abnormal_type}")
        alarm_at, rang, hit = _arm_alarm_and_wait(
            dev, r, wait_sec=wait_sec, alarm_wait=alarm_wait)
        return {"method": "real", "weather_source": "simulate_weather_memory",
                "target_date": day, "abnormal_type": abnormal_type, "simulate_accepted": True,
                "alarm_at": alarm_at, "alarm_rang": rang, "card_text": hit,
                "retried": False, "wait_sec": wait_sec}

    try:
        return _run_real_body(dev, r, target, int(abnormal_type), int(wait_sec),
                              int(alarm_wait), int(hour), int(minute))
    finally:
        _restore_weather_app(dev, r)


def _run_real_body(dev: Device, r: Runner, target, abnormal_type: int,
                   wait_sec: int, alarm_wait: int, hour: int, minute: int) -> dict:
    """`run_real` 的主体，单独拆出来只为让外层 finally 能兜住任何异常。"""

    # 1) 打开天气 App，让它 ingest 一次真实天气快照
    open_weather_app(dev, r)

    # 2) 时间调到当天 12 点前（默认固定 11:28，确定性优先）
    r.step(f"把系统时间调到 {target.isoformat()} "
           f"{int(hour):02d}:{int(minute):02d}（当天 12 点前）")
    set_system_datetime(dev, r, target, int(hour), int(minute))
    if device_date(dev) != target:
        raise UiError(f"设备未切换到 {target}，停止写入天气")
    r.ok(f"设备时间 {dev.shell('date').strip()}")

    # 3) 用户给的 logcat 查询，看天气记忆注入情况
    r.step("查 logcat 看天气记忆注入情况")
    dumps = weather_logs(dev)
    if dumps:
        r.log(f"命中 {len(dumps)} 行，前 3 行：")
        for line in dumps[:3]:
            r.log(f"  {line[:180]}")
    else:
        r.log("还没命中任何天气记忆日志（打开天气 App 后可能要多等一会儿）")
        time.sleep(5.0)
        dumps = weather_logs(dev)
        r.log(f"再查一次命中 {len(dumps)} 行")

    accepted, detail = False, "未使用调试服务，使用 MMKV 天气输入"

    # 直接构造天气名称和异常类型：直接写 App 的天气记忆（不进 test brain）
    r.step(f"把「{target.isoformat()} 异常天气 {int(abnormal_type)}」写进 App 的天气记忆")
    r.log("提示：天气 App 与网络会一直冻到整轮结束，否则新记录会被天气云回刷盖掉")
    try:
        memory_json = inject_weather_memory(
            dev, r, target, int(abnormal_type), keep_frozen=True)
    finally:
        # 注入期间 App 是被 `pm disable-user` 冻住的，不管成没成都得恢复，
        # 否则后面闹钟、卡片全都没戏
        unfreeze_atomic(dev, r)
    weather_source = "mmkv_memory"

    # 7) 重启一次 atomicbrain 进程，让 SmartTrafficDismissCoordinator 重新订阅
    #    alarm_list —— 这是 ability 44（末闹 DISMISS）能通过的唯一前提。
    #    不打开 test brain 界面：只 `am force-stop`，系统 1 秒内会自己把它拉起
    #    （实测 pid 立刻换新，订阅恢复，`isLastMorningAlarmDismissed=true` 正常打印）。
    r.step("重启 atomicbrain 进程（恢复末闹监听的订阅）")
    r.log(f"  重启前 pid：{(dev.shell(f'pidof {ATOMIC_PACKAGE}') or '').strip() or '无'}")
    dev.shell(f"am force-stop {ATOMIC_PACKAGE}")
    new_pid = ""
    for _ in range(15):
        time.sleep(1.0)
        new_pid = (dev.shell(f"pidof {ATOMIC_PACKAGE}") or "").strip()
        if new_pid:
            break
    r.ok(f"  进程已重启，pid：{new_pid or '（15 秒内没被拉起，继续往下走）'}")
    time.sleep(2.5)

    # 8) 只读 logcat 复核
    mem_ok, mem_raw = memory_verdict(dev)
    if mem_raw:
        for line in mem_raw.splitlines()[-3:]:
            r.log(f"  {line[:180]}")

    # 9~11) 设闹钟 → 息屏等响 → 关闹钟 → 解锁 → 等卡
    alarm_at, rang, hit = _arm_alarm_and_wait(
        dev, r, wait_sec=int(wait_sec), alarm_wait=int(alarm_wait))

    return {
        "method": "real",
        "abnormal_type": int(abnormal_type),
        "target_date": target.isoformat(),
        "weather_source": weather_source,
        "memory_json": memory_json[:400],
        "simulate_accepted": accepted,
        "simulate_detail": detail,
        "weather_log_lines": len(dumps),
        "memory_abnormal": mem_ok,
        "alarm_at": alarm_at,
        "alarm_rang": rang,
        "retried": False,
        "card_text": hit,
        "wait_sec": int(wait_sec),
    }


def run(dev: Device | None = None, emit=None, *,
        method: str = "real",
        abnormal_type: int = ABNORMAL_TYPE,
        off_sec: int = OFF_SECONDS,
        wait_sec: int = WAIT_CARD_SEC,
        alarm_wait: int = ALARM_WAIT_SEC,
        hour: int = REAL_HOUR, minute: int = REAL_MINUTE,
        unlock_retries: int = 3,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    # 触发方式已删到只剩真实链路（直投卡片 / 调试页 MOCK 已删除，用户 m00239）。
    # 老前端可能还带过来 method=direct/mock：不报错、只记一行，一律走真实链路。
    if method not in ("real", "direct", "mock", ""):
        raise UiError(f"未知触发方式 {method!r}，现在只保留 real（真实链路）")
    if method != "real":
        r.log(f"触发方式 {method!r} 已下线（直投/调试页 MOCK 已删除），本次走真实链路")
    if not (20 <= wait_sec <= 240):
        raise UiError("wait_sec（解锁后等卡片）必须在 20~240 秒之间")
    if not (10 <= alarm_wait <= 300):
        raise UiError("alarm_wait（等闹钟响）必须在 10~300 秒之间")
    # 前端 select 下发的是字符串（"7"），这里统一转成整数再比白名单
    try:
        abnormal_type = int(abnormal_type)
    except (TypeError, ValueError):
        raise UiError(
            f"abnormal_type={abnormal_type!r} 不是数字（可选 "
            f"{ABNORMAL_WHITELIST}：7 暴雨 / 10 大雨 / 12 中雨 / 15 雷雨）")
    if abnormal_type not in ABNORMAL_WHITELIST:
        raise UiError(
            f"abnormal_type={abnormal_type} 不在白名单 {ABNORMAL_WHITELIST} 里"
            "（7 暴雨 / 10 大雨 / 12 中雨 / 15 雷雨）")
    # 规则 2 的时间窗是 00:00~11:59，12 点之后设的 dismiss_latch 一定不满足
    try:
        hour, minute = int(hour), int(minute)
    except (TypeError, ValueError):
        raise UiError(f"系统时间 {hour!r}:{minute!r} 不是合法时分")
    if not (0 <= hour <= 11):
        raise UiError(
            f"真实链路的系统时间必须在当天 12 点前（规则 2 的时间窗是 "
            f"00:00~11:59），收到 {hour:02d}:{minute:02d}")

    access = weather_access(dev, r)
    try:
        out = run_real(dev, r, access=access, abnormal_type=abnormal_type,
                       wait_sec=wait_sec, alarm_wait=alarm_wait,
                       hour=int(hour), minute=int(minute))
    finally:
        # 跑挂了也把屏幕恢复成常亮，别让设备停在「息屏/等闹钟」的半路状态
        try:
            dev.stayon(True)
        except Exception:
            pass

    r.step("确认智慧建议卡片")
    hit = out.get("card_text")

    # 先把桌面收口到「挂着智慧建议小部件」的那一页 —— 这是硬要求：
    # 触发完成后必须停在能看到智能路况卡片的分页上。
    #
    # 以前这句话只落在 r.confirm() → main._confirm_fn → card_probe.
    # find_card_anywhere → ensure_home_before_confirm 这条链上，而 logcat 一
    # 命中 `bool(hit)` 就把 r.confirm() 短路掉了（见下面原来那行
    # `ok = bool(hit) or r.confirm()`），于是走 logcat 兜底时桌面停在了
    # 用户刚划到的别的分页（用户实测反馈：触发完成没回到智慧建议那页）。
    # 其它场景（省电建议 / 停电 / 闹钟）都在 confirm 之前显式收口，只有这里漏了。
    ensure_home_before_confirm(dev, r)

    shown = None      # 最终报给用户看的那条卡片文案
    if hit:
        # logcat 只能证明卡「生成过」，它常被早安卡挤到轮播第 3 张，
        # 桌面第一屏根本看不见。这里翻一轮轮播把它翻出来：既让用户真的
        # 看到卡停在哪一屏，也把实拍图收进卡片库（以前 logcat 短路时
        # r.confirm() 不执行，卡片库就一直不更新）。
        found = None
        for scan in range(2):
            r.check()
            r.log(f"第 {scan + 1} 轮上滑智慧建议堆叠，查找智能路况卡片")
            try:
                found = card_probe.find_card_anywhere(
                    dev, TRAFFIC_KEYWORDS, log=r.log)
            except UiError as exc:
                r.log(f"翻轮播找卡片失败：{exc}")
            if found is not None:
                break
            if scan == 0:
                time.sleep(2.0)
        if found is not None:
            shown = found.text
            out["card_where"] = found.where
            out["card_box"] = found.box
            out["card_index"] = found.index
            # 交给 main.py 的自动识别做截图入库：设了 pre_hit 它会直接复用
            # 这次命中，不再重扫一遍（省掉最长 90 秒的识别循环和 pm clear）。
            r.pre_hit = found
            ok = r.confirm()
        else:
            raise UiError("日志显示智能路况已触发，但两轮上滑智慧建议堆叠后"
                          "仍未在桌面看到卡片；不能确认抽卡成功。")
    else:
        ok = r.confirm()
    if not ok:
        hint = (
            "常见原因：①天气记忆没有保持白名单内的异常天气值；"
            "②闹钟没响或没被关掉，dismiss_latch 没写入；"
            "③当天额度已用掉（ability 22 每天 1 次）")
        raise UiError(
            f"等了 {int(wait_sec)} 秒，既没在桌面看到智能路况卡片，"
            f"日志里也没有 tvTitle 含「智能路况」的渲染记录。{hint}")
    r.ok(f"已确认智能路况卡片：{shown or hit or '人工确认'}")

    dev.stayon(False)
    out["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
    out["steps"] = r._no
    out["ok"] = True
    out["triggered"] = bool(hit)
    out["card_shown"] = shown or ""
    out["rule_id"] = RULE_ID
    seen = "智慧建议出现「智能路况」" if hit else "但桌面上没有等到卡片"
    out["summary"] = (
        f"完成真实链路（全程没打开 test brain）：打开天气 App → 系统时间调到 {out.get('target_date')} "
        f"{int(hour):02d}:{int(minute):02d}（12 点前）→ 写入天气记忆 → "
        f"设 {out.get('alarm_at')} 的闹钟 → "
        f"息屏等响（{'已响并关闭' if out.get('alarm_rang') else '未响'}）→ "
        f"解锁回桌面 → {seen}。")
    return out


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="智能路况卡片（只走真实链路）")
    ap.add_argument("--wait-sec", type=int, default=WAIT_CARD_SEC)
    args = ap.parse_args()

    try:
        out = run(emit=_cli_emit, wait_sec=args.wait_sec)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
