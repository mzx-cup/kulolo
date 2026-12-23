"""运行时上下文：Session、多设备事件缓存、ADB/scrcpy 设备发现与型号能力探测。

合并原 main.py 的 state 与 devices 两块，避免两者互相依赖。"""
from __future__ import annotations


import argparse
import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app.cards.card_art_worker as card_art_worker

import adbutils
import app.infra.app_version as app_version
_START_VERSION = app_version.VERSION
import app.infra.github_update as github_update
import app.infra.updater as updater
import app.infra.app_log as app_log
import app.cards.card_gallery as card_gallery
import app.domain.run_history as run_history
import app.cards.card_probe as card_probe
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock
import app.devices.capabilities as capabilities
import app.cards.freq_control as freq_control
import app.domain.locale_kit as locale_kit
import app.devices.locale_switch as locale_switch
import app.infra.runtime_paths as runtime_paths
import app.scenarios.scenario_alarm as scenario_alarm
import app.scenarios.scenario_airport_security as scenario_airport_security
import app.scenarios.scenario_alarm_close as scenario_alarm_close
import app.scenarios.scenario_alarm_prompt as scenario_alarm_prompt
import app.scenarios.scenario_app_suggest as scenario_app_suggest
import app.scenarios.scenario_transsion_work as scenario_transsion_work
import app.scenarios.scenario_baggage_carousel as scenario_baggage_carousel
import app.scenarios.scenario_birthday as scenario_birthday
import app.scenarios.scenario_boomplay_music as scenario_boomplay_music
import app.scenarios.scenario_visha_music as scenario_visha_music
import app.scenarios.scenario_courier as scenario_courier
import app.scenarios.scenario_cross_region as scenario_cross_region
import app.scenarios.scenario_festival as scenario_festival
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_greeting as scenario_greeting
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_anti_peek_notice as scenario_anti_peek_notice
import app.scenarios.scenario_app_lock as scenario_app_lock
import app.scenarios.scenario_train_card as scenario_train_card
import app.scenarios.scenario_power_outage as scenario_power_outage
import app.scenarios.scenario_power_outage_171 as scenario_power_outage_171
import app.scenarios.scenario_suggestion_171 as suggestions
import app.scenarios.scenario_power_outage_171_24 as scenario_power_outage_171_24
import app.scenarios.scenario_power_outage_restore_171 as scenario_power_outage_restore_171
import app.scenarios.scenario_traffic_warning_171 as scenario_traffic_warning_171
import app.scenarios.scenario_traffic_restore_171 as scenario_traffic_restore_171
import app.scenarios.scenario_water_outage_warning_171 as scenario_water_outage_warning_171
import app.scenarios.scenario_water_outage_restore_171 as scenario_water_outage_restore_171
import app.scenarios.scenario_power_restore as scenario_power_restore
import app.scenarios.scenario_power_saving as scenario_power_saving
import app.scenarios.scenario_satellite as scenario_satellite
import app.scenarios.scenario_smart_traffic as scenario_smart_traffic
import app.scenarios.scenario_storage_saving as scenario_storage_saving
import app.scenarios.scenario_storage_saving_video as scenario_storage_saving_video
import app.scenarios.scenario_abnormal_weather as scenario_abnormal_weather
import app.scenarios.scenario_summary_report as scenario_summary_report
import app.scenarios.scenario_personal_knowledge as scenario_personal_knowledge
import app.scenarios.scenario_dual_system as scenario_dual_system
import app.scenarios.scenario_worship_mode as scenario_worship_mode
import app.scenarios.scenario_battery as scenario_battery
import app.scenarios.scenario_transfer_ride as scenario_transfer_ride
import app.scenarios.scenario_train_transfer as scenario_train_transfer
import app.scenarios.scenario_train_gate as scenario_train_gate
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import Device, UiError, ScenarioStopped
from app.runtime.registry import LOCALE_PARAM, SCENARIOS, SCRPCY_CANDIDATES, SCRPCY_SEARCH_ROOTS, _scenario_env



_lock = threading.Lock()
_emit_lock = threading.Lock()   # 事件写入专用锁：识别循环里频繁 emit 不应阻塞 /api/status

# ── 多设备并发：每台设备一个 Session ──────────────────────────────────
#
# 以前这里是一堆模块级单例（_state / _ctrl / _events / _confirm_state / _dev…），
# 天生只能跑一台设备：第二台只要一点运行就会撞上「已有任务在运行」。
# 现在按串号拆成 Session，一台设备一份上下文；场景侧一行都不用改 ——
# 场景拿到的 emit / control / confirm_fn / ask_fn 本来就是参数，它们从不 import main。
EVENT_LIMIT = 4000   # 每台设备最多留这么多条事件，跑久了自动滚掉最老的

_selected: str | None = None   # 前端「正在查看」的串号；失效后自动回落
# 上一次「看到过任何设备」的时刻：用来识别「设备刚还在、这一瞬列表空了」的
# transport 重注册窗口（插第二台时必然发生），见 _status 里的补采逻辑。
_last_devs_seen: float = 0.0
_model_cache: dict[str, str] = {}   # serial -> ro.product.model，读过就记住
# 下面四个都是 serial -> (时间戳, 结果)：多台设备各测各的，不能共用一份。
_country_cache: dict[str, tuple[float, dict]] = {}      # 国家检测，10 秒缓存
_root_cache: dict[str, tuple[float, dict]] = {}         # root 检测，10 秒缓存
_fans_cache: dict[str, tuple[float, dict]] = {}         # FANS 版检测，10 秒缓存
_model_info_cache: dict[str, tuple[float, dict]] = {}   # 型号检测，30 秒缓存
_caps_cache: dict[str, tuple[float, dict]] = {}         # 能力快照（给前端置灰用），60 秒
_caps_warming: set[str] = set()
_CAPS_TTL = 60.0

# /api/status 里每条 adb 探针的超时（秒）。状态轮询 3~5 秒一次，插两台时只要有一台
# transport 半死（拔线瞬间、授权弹窗挂着），默认 600 秒 socket 超时会让整页卡在
# 「正在重新检测设备…」。给个短超时，到点当「未知」返回，页面照常渲染。
_STATUS_PROBE_TIMEOUT = 3.0

# 读设备列表专用 client：adbutils 全局那个 `adb` 有两处不合用 ——
#   1) 它的 socket_timeout 是 None（等于阻塞无限），adb server 卡住时这个调用会挂死；
#   2) `device_list()` 会对每台设备单独往返一次 `get_state()`，而 `iter_device()`
#      里写死了 `if info.state != "device": continue` —— offline / unauthorized 的
#      设备被整条丢掉，状态接口里那条「状态异常（offline）」分支几乎走不到。
# `AdbClient.list()` 只发一次 `host:devices` 就把串号和状态一起拿回来（docstring
# 明写 including offline），既不逐台往返，也不会因为其中一台半死而整张表清空。
_ADB_CLIENT = adbutils.AdbClient(socket_timeout=_STATUS_PROBE_TIMEOUT)


class Session:
    """一台设备的独立运行上下文。原先「全进程唯一」的东西都搬到了这里。

    每台设备各自持有：设备句柄、事件流（含独立自增 id）、运行快照、上次结果、
    暂停/结束开关、卡片确认与前置询问的等待状态。这样两台设备可以同时跑同一张
    或不同的卡片，事件、进度、暂停、结束全都互不干扰。
    """

    __slots__ = ("serial", "dev", "events", "seq", "run", "prev_run", "ctrl",
                 "confirm_evt", "confirm_state", "ask_evt", "ask_state", "thread",
                 "locale_stash")

    def __init__(self, serial: str):
        self.serial = serial
        self.dev: Device | None = None
        self.events: list[dict] = []
        self.seq = 0
        self.run = {"running": False, "result": None, "error": None,
                    "scenario": None, "started_at": None, "finished_at": None}
        self.prev_run = {"id": None, "ok": False}
        self.ctrl = {"paused": False, "stop": False}
        self.confirm_evt = threading.Event()
        # reason / reason_text：自动识别失败时，为什么没出卡（见 freq_control
        # .classify_failure）。它是「先报原因、再自动切时间重试」的输入 ——
        # 没有它，前端只能报一句「没找到卡片」，用户不知道该重跑还是等下个月。
        self.confirm_state = {"pending": False, "ok": None,
                              "reason": "", "reason_text": ""}
        self.ask_evt = threading.Event()
        self.ask_state = {"pending": False, "ok": None, "prompt": ""}
        self.thread: threading.Thread | None = None
        # 触发语言快照：跑之前读到的系统语言。只有本轮真的切过语言才记，
        # 收尾时按它还原（取走即删，第二次返回 None —— 和停电三张卡的
        # _REGION_STASH 是同一套幂等写法）。
        self.locale_stash: dict | None = None

    # ---- 事件流：一台设备一条，id 用进程内全局递增 ----
    #
    # id 全局递增（不是每台各从 1 开始）：这样「不带 serial 拉全部事件」时
    # 几台设备的流合并起来仍然是一条严格递增的序列，一条游标就能同时跟住
    # 所有设备；而单台的事件 id 也必然递增，所以 ?serial= 的按台游标照样能用。
    def emit(self, e: dict) -> None:
        global _ev_seq
        with _emit_lock:
            e = dict(e)
            _ev_seq += 1
            self.seq = _ev_seq
            e["id"] = self.seq            # 全局递增，前端一条游标跟所有设备
            e["ts"] = round(time.time(), 3)
            e["serial"] = self.serial
            self.events.append(e)
            if len(self.events) > EVENT_LIMIT:
                del self.events[:len(self.events) - EVENT_LIMIT]
        # 锁外落盘：写文件慢不能挡住别台设备 emit（内存事件流才是前端的实时来源）。
        app_log.event(e)

    def log(self, msg: str, no: int = 0) -> None:
        self.emit({"t": "log", "no": no, "msg": msg})

    def events_after(self, after_id: int) -> list[dict]:
        with _emit_lock:
            return [dict(e) for e in self.events if e["id"] > after_id]

    def snapshot(self) -> dict:
        """给 /api/status、/api/events 用的运行快照。

        必须带 result：多机时前端「正在看的那台」用的就是这份快照（d.runs[serial]），
        不带 result 的话成功跑完的机器前端拿不到 confirmed_ok / summary，
        进度会永远停在 95%、结算动效也不会触发 —— 出卡的机器显示「未出卡」，
        没出卡的反而因为 error 字段有值能正常结算（木桶效应）。

        不用 _lock：snapshot 是纯读操作（Python dict 读在 GIL 下原子），
        用 _lock 会被场景执行线程长期持有导致 HTTP API 阻塞超时。"""
        return {"serial": self.serial,
                "running": bool(self.run["running"]),
                "paused": bool(self.ctrl["paused"]),
                "result": self.run["result"],
                "scenario": self.run["scenario"],
                "started_at": self.run["started_at"],
                "finished_at": self.run["finished_at"],
                "error": self.run["error"]}

    def full_run(self) -> dict:
        """不用 _lock（同 snapshot，纯读操作）。"""
        return {k: self.run[k] for k in
                ("running", "result", "error", "scenario",
                 "started_at", "finished_at")} | {"paused": self.ctrl["paused"],
                                                 "serial": self.serial}


_SESSIONS: dict[str, Session] = {}
_ev_seq = 0   # 全局事件序号：合并多台事件流时保证 id 唯一且递增


def _session(serial: str) -> Session:
    """按串号拿 Session（没有就建一个）。串号允许为空串（当前没有设备）。"""
    key = str(serial or "")
    # 纯读 + dict get/set 在 GIL 下原子，不用 _lock
    sess = _SESSIONS.get(key)
    if sess is None:
        sess = _SESSIONS[key] = Session(key)
    return sess


def _peek_session(serial: str) -> "Session | None":
    """只查不建：给「只想读状态」的地方用，避免凭空造出一条空会话。"""
    return _SESSIONS.get(str(serial or ""))


def _all_sessions() -> list["Session"]:
    # 纯读操作，不用 _lock（Python dict 读在 GIL 下原子）
    return list(_SESSIONS.values())


def _any_running() -> bool:
    """任意一台设备是否有场景在跑 —— adb 自愈敢不敢动手就看它。"""
    # 纯读操作，不用 _lock
    return any(s.run["running"] for s in _SESSIONS.values())


def _running_serials() -> list[str]:
    # 纯读操作，不用 _lock
    return [s.serial for s in _SESSIONS.values() if s.run["running"]]


def _resolve_serial(raw: object = None) -> str:
    """把请求里的 serial 解析成真实串号：显式给的 → 当前查看的 → 第一台在线的。"""
    s = str(raw or "").strip()
    if s:
        return s
    if _selected:
        return _selected
    for serial, st in _split_devices(_adb_devs())[0]:
        if st == "device":
            return serial
    return ""


def _serial_pending(kind: str) -> str:
    """哪台设备正在等前端答复（confirm / ask）。

    两台设备几乎同时跑到「卡片是否已触发」那一问时，前端如果没带串号，
    默认按 _selected 答就可能答到另一台身上 —— 先找真正在等的那台。
    """
    with _lock:
        for sess in _SESSIONS.values():
            st = sess.ask_state if kind == "ask" else sess.confirm_state
            if st["pending"]:
                return sess.serial
    return ""


def _caps_for(serial: str, dev) -> dict:
    """单台设备的「能跑哪些卡」快照：国家 / root / FANS / 型号。

    多设备下每台各自一份（老代码只有当前设备一份，切设备就得重测）。
    60 秒缓存；设备正在跑场景时只回旧值 —— 状态接口每 3~5 秒被拉一次，
    不能让 root/fans/modelInfo 那几条 adb shell 去打扰正在跑的场景。
    """
    now = time.time()
    hit = _caps_cache.get(serial)
    if hit and now - hit[0] < _CAPS_TTL:
        return hit[1]
    if hit is not None:
        sess = _session(serial)
        if sess.run["running"]:
            return hit[1]
    caps = {"country": _device_country(dev), "root": _device_root(dev),
            "fans": _device_fans(dev), "modelInfo": _device_model_info(dev)}
    _caps_cache[serial] = (now, caps)
    return caps


def _warm_caps_async(serials: list[str]) -> None:
    """后台把非当前设备的「能力快照」预热出来，别让 /api/status 被拖慢。

    每台机器要跑 4 组探测（其中 modelInfo 是 6 条 getprop），串行做完再返回
    会让状态接口在设备一多时明显变卡；前端只是用这些字段决定「一键运行」
    要不要置灰，晚一个轮询周期拿到完全无所谓。
    """
    todo: list[str] = []
    with _lock:
        for s in serials:
            if s and s not in _caps_warming and s not in _caps_cache:
                _caps_warming.add(s)
                todo.append(s)
    if not todo:
        return

    def _work() -> None:
        try:
            for s in todo:
                try:
                    sess = _session(s)
                    if sess.run["running"]:
                        continue
                    dev = get_device(s)
                    _caps_for(s, dev)
                except Exception:  # noqa: BLE001 —— 预热失败下一轮再来
                    continue
        finally:
            with _lock:
                for s in todo:
                    _caps_warming.discard(s)

    threading.Thread(target=_work, name="warm-caps", daemon=True).start()

# NOTE 系列机型：纪念日策划案卡片（anniversary）在这些机型上实测不出卡
# （轮播翻满一圈也找不到），前端据此把按钮置灰。
# 遇到新机型往这里加一行即可 —— 用白名单而不是正则，避免误伤其他机型。
NOTE_MODELS = (
    "X6766", "X6765", "X6878", "X6886", "X6833", "X6836",
)
_last_adb_chase = 0.0   # 最近一次 adb 自愈尝试的时间戳（节流用）
# 启动时解析出的 adb 绝对路径。打包后 PATH 里没有 adb，只有资源目录里那份；
# 源码直跑时通常解析到系统安装的 adb。解析不到就退回裸 "adb" 交给 PATH。
_ADB: str | None = runtime_paths.bootstrap()
_SCRCPY_UNSET = object()
_scrcpy: object = _SCRCPY_UNSET   # 未解析哨兵；解析后缓存 str | None


def _find_scrcpy() -> str | None:
    """定位 scrcpy.exe。结果缓存，避免每 5 秒的 /api/status 反复扫盘。

    顺序：SCRCPY_PATH 环境变量 -> PATH -> 已知候选 -> 常见目录下扫一层。
    """
    global _scrcpy
    if _scrcpy is not _SCRCPY_UNSET:
        return _scrcpy  # type: ignore[return-value]
    found = os.environ.get("SCRCPY_PATH") or shutil.which("scrcpy")
    if not found:
        # 打包后 scrcpy 若一起塞进了资源目录，优先用那份（不依赖用户装在哪）
        for cand in (runtime_paths.resource_path("scrcpy", "scrcpy.exe"),
                     runtime_paths.resource_path("scrcpy.exe")):
            if cand.is_file():
                found = str(cand)
                break
    if not found:
        for cand in SCRPCY_CANDIDATES:
            if Path(cand).is_file():
                found = cand
                break
    if not found:
        for root in SCRPCY_SEARCH_ROOTS:
            r = Path(root)
            if not r.is_dir():
                continue
            hits = sorted(r.glob("*/scrcpy.exe")) + sorted(r.glob("scrcpy*/scrcpy.exe"))
            if hits:
                found = str(hits[0])
                break
    _scrcpy = found or None
    return _scrcpy  # type: ignore[return-value]


def _probe_shell(dev, cmd: str, timeout: float = 8.0) -> str:
    """状态接口用的探针命令：优先走带超时、不重试的通道，返回去空白的字符串。

    为什么需要它：`Device.shell()` 走 `_call()`，遇到传输层抖动会重试三次、每次
    还等 `_wait_transport(20s)`；底层 socket 超时又是 adbutils 的默认 600 秒。
    状态轮询每 3~5 秒就要问一遍国家/root/FANS，插两台时只要有一台的 transport
    半死（拔线瞬间、授权弹窗挂在那儿），页面就会一直停在「正在重新检测设备…」。
    `Device.shell_timeout()` 不重试、超时返回 None，正是为这种探针场景准备的。

    拿不到就返回空串：三个调用方的判据都是「空 = 未知」，未知不拦用户。
    """
    fn = getattr(dev, "shell_timeout", None)
    if fn is not None:
        try:
            return (fn(cmd, timeout=timeout) or "").strip()
        except Exception:  # noqa: BLE001 —— 非超时的异常也当成「没读到」
            return ""
    return (dev.shell(cmd) or "").strip()


def _device_country(dev) -> dict:
    """读设备 OOBE 国家，判断是否为中国 / 孟加拉。结果给前端做「一键运行」置灰依据。

    为什么需要它：节日祝福卡片（`festival_*`）依赖 OOBE 国家=中国才会触发，
    礼拜模式卡片（`worship_mode`）依赖 OOBE 国家=孟加拉（规则 10098 里
    `ability 29 CountryArea CONTAIN ["BD"]`）才会触发。以前是场景跑到一半弹
    一个「是否已在 OOBE 里把国家调整到中国？」让人点。现在改成开跑前就自动
    检测，前端把按钮置灰并写明原因，用户点不了也就不会白等两分钟再失败。

    判据（实测 X6766 / LK7k）：
      * `persist.tr_oobe.country`  —— 主判据，XOS 在 OOBE 里写入的就是它；
      * `persist.sys.locale` 的 `-CN` 后缀 —— 兜底（部分机型只改语言）。
    两个都读不到时返回 unknown，前端**不**据此置灰（宁可放行也别误拦）。
    `is_bd` 只看 OOBE 国家（locale 的 `-BD` 只是语言区域，不能当国家用），
    读不到同样是 None = 放行。

    每次 /api/status 都调，但 adb 往返一次约 80ms，且带 10 秒缓存，
    对 3~5 秒一次的状态轮询没有压力。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _country_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"country": "", "is_cn": None, "is_bd": None, "source": ""}
    try:
        raw = _probe_shell(dev, "getprop persist.tr_oobe.country")
        if raw:
            out.update(country=raw, is_cn=(raw.upper() == "CN"),
                       is_bd=(raw.upper() == "BD"), source="oobe")
        else:
            loc = _probe_shell(dev, "getprop persist.sys.locale")
            out["country"] = loc
            if loc:
                out.update(is_cn=loc.upper().endswith("-CN"), source="locale")
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _country_cache[serial] = (now, out)
    return out


_MODEL_PROPS = (
    "ro.product.odm.model",      # Infinix X6765  ← 最像人读的
    "ro.product.vendor.model",   # Infinix X6765
    "ro.product.device",         # Infinix-X6765
    "ro.build.product",          # Infinix-X6765
    "ro.product.name",           # X6765-OP
    "ro.product.model",          # XYZ / XXX —— 厂商占位名，基本不可用
)
_MODEL_PLACEHOLDERS = frozenset({"xyz", "xxx", "unknown", "null", "none", "android"})


def _read_props(serial: str, timeout: float = 8.0) -> dict[str, str]:
    """一次 adb 往返读回全部系统属性（getprop 不带参数）。

    逐个 prop.get(key) 六次往返要 0.4 秒上下，而 /api/status 是每 3~5 秒
    被拉一次的接口，多机时这点延迟会叠加成「设备识别不出来」。

    **必须给 timeout**：adbutils 的默认 socket 超时是 600 秒，插两台时只要
    某台的 transport 半死（拔线瞬间、调试授权弹窗挂在那儿），这条 getprop
    能把整个 /api/status 拖到十分钟不返回 —— 前端没有请求超时，页面就会
    一直停在「正在重新检测设备…」。超时就抛 AdbTimeout，由调用方降级成
    「型号读不到、退回串号」。
    """
    raw = adbutils.adb.device(serial=serial).shell("getprop", timeout=timeout) or ""
    out: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("[") or "]: [" not in line:
            continue
        key, _, rest = line[1:].partition("]: [")
        out[key.strip()] = rest.rstrip("]").strip()
    return out


def _pretty_model(value: str) -> str:
    """Infinix-X6765 → Infinix X6765（只在本段是纯字母品牌名时才动）。"""
    value = (value or "").strip()
    if not value or " " in value or "-" not in value:
        return value
    head = value.split("-", 1)[0]
    if len(head) >= 3 and head.isalpha():
        return value.replace("-", " ")
    return value


def _device_model(serial: str) -> str:
    """机型显示名（如 Infinix X6765）。串号是内部编号，界面上给用户看机型更直观。

    为什么不能只读 ro.product.model：实测传音/Infinix 机上它是厂商占位名
    （X6765 上 ro.product.model = XYZ、ro.product.marketname = XXX），于是
    **所有**同品牌机器都叫 XYZ —— 同一个型号插两台，前端的设备胶囊和多机
    浮层就渲染出两个一模一样的名字，看着像「识别不到」。真正的型号藏在别的
    属性里，按 _MODEL_PROPS 的顺序逐个降级，取第一个不是占位名的。

    只读一次就缓存：同一台机器的属性不会变，而 /api/status 每 5 秒被拉一次，
    每次都去问 adb 纯属浪费往返。
    """
    if serial in _model_cache:
        return _model_cache[serial]
    name = ""
    try:
        props = _read_props(serial)
        for key in _MODEL_PROPS:
            val = (props.get(key) or "").strip()
            if val and val.lower() not in _MODEL_PLACEHOLDERS:
                name = val
                break
    except Exception:  # noqa: BLE001 —— 读不到就留空，前端退回串号
        name = ""
    name = _pretty_model(name)
    if name:
        _model_cache[serial] = name
    return name


def _device_label(model: str, serial: str, dup: bool) -> str:
    """设备在界面上的唯一名字。

    dup = 这一批里还有别的设备和它同机型（同型号插两台、或属性全都读不到），
    这时必须带上串号尾段，否则两个胶囊/两行浮层长得一模一样，用户分不清。
    """
    base = (model or "").strip()
    tail = serial[-4:] if len(serial) > 4 else serial
    if not base:
        return f"设备 · {tail}"
    return f"{base} · {tail}" if dup else base


def _err_name(serial: str) -> str:
    """报错文案里的设备名：`机型 · 尾4位`，读不到机型就只给尾4位。

    为什么不在报错路径上现读一次型号：报错往往正是设备半死的时候，再去
    getprop 一次只会把「设备异常」变成「等 8 秒才告诉你设备异常」。机型名
    在设备健康时就读过、缓存在 _model_cache 里，这里只查缓存。

    为什么要带尾段：同型号插两台时两条报错会写成同一个名字，用户分不清是
    哪台掉了 —— 而报错恰恰是他最需要分清的时候。
    """
    s = (serial or "").strip()
    if not s:
        return "设备"
    return _device_label(_model_cache.get(s, ""), s, True)


def _device_entries(devs: list[tuple[str, str]]) -> list[dict]:
    """ /api/status.devices 的内容：serial / state / model / label。

    label 是给界面直接用的唯一名（见 _device_label）；model 保留原始机型名，
    兼容只认 model 的老前端。
    """
    names: dict[str, str] = {}
    online = [s for s, st in devs if st == "device"]
    # 每台要读一次 getprop（一次往返 0.07 秒，半死设备会顶到 8 秒超时）。串行读
    # 的话总耗时是各台相加：两台同型号插一起、其中一台 transport 半死，另一台的
    # 机型名得等它超时才出来，这段时间前端只能显示「设备 · 尾号」，看着就像
    # 「明明插着却识别不到」。并发读，总耗时退化成最慢的那台。
    if len(online) > 1:
        got: dict[str, str] = {}
        got_lock = threading.Lock()

        def _read_one(serial: str) -> None:
            name = _device_model(serial)
            with got_lock:
                got[serial] = name

        workers = [threading.Thread(target=_read_one, args=(s,),
                                    name=f"devname-{s[-4:]}", daemon=True)
                   for s in online]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        names.update(got)
    for serial, state in devs:
        if serial in names:
            continue
        # 掉线/未授权设备不读型号：读也读不到，还会让每次轮询都白跑一次 adb 往返
        names[serial] = _device_model(serial) if state == "device" else ""
    counts: dict[str, int] = {}
    for serial, _state in devs:
        key = names[serial].strip().lower()
        counts[key] = counts.get(key, 0) + 1
    return [
        {
            "serial": serial,
            "state": state,
            "model": names[serial],
            "label": _device_label(names[serial], serial,
                                   counts.get(names[serial].strip().lower(), 0) > 1),
        }
        for serial, state in devs
    ]


def _find_scrcpy_async() -> str | None:
    """`_find_scrcpy()` 的非阻塞版：只在后台线程里扫一次，状态接口立刻返回。

    为什么必须这样：`_find_scrcpy` 会去 `D:\\`、`C:\\Program Files` 这类根目录
    各扫一层 `*/scrcpy.exe`。冷缓存时这一步在机械盘上能卡十几秒，而
    `/api/status` 是前端每 3~5 秒拉一次的接口 —— 于是整个页面「连设备都检测
    不出来」，报错却是超时，根本不像 scrcpy 的问题（实测踩过）。

    扫描结果沿用 `_scrcpy` 缓存：第一次返回 None（前端先禁用按钮），
    后台扫完之后的下一轮轮询就能拿到真路径。
    """
    global _scrcpy
    if _scrcpy is not _SCRCPY_UNSET:
        return _scrcpy  # type: ignore[return-value]

    def _work() -> None:
        try:
            _find_scrcpy()
        except Exception:  # noqa: BLE001 —— 扫描失败就当没找到，不该影响状态接口
            pass

    threading.Thread(target=_work, name="find-scrcpy", daemon=True).start()
    return None


def _device_model_info(dev) -> dict:
    """读设备型号并判断是否 NOTE 系列（纪念日策划案卡在 NOTE 系列上不出卡）。

    为什么不能只看 `ro.product.model`：实测这台机器它返回的是 `XYZ`
    （厂商占位名），真正的型号藏在别的属性里：
        ro.product.device      = Infinix-X6766
        ro.product.name        = X6766-OP
        ro.build.product       = Infinix-X6766
        ro.product.odm.model   = Infinix X6766
    所以把几个字段拼起来一起匹配型号编号。

    NOTE 系列判据：型号串里出现 `X6766` / `X6765` / `X6878` 这类 **X+4 位数字**，
    且属于已知 NOTE 型号集。用「已知集合」而不是「X\\d{4} 正则」是故意的：
    以后遇到新的 NOTE 型号，往 NOTE_MODELS 里加一行就行，不会误伤别的机型。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _model_info_cache.get(serial)
    if hit and now - hit[0] < 30:
        return hit[1]

    keys = ("ro.product.model", "ro.product.device", "ro.product.name",
            "ro.build.product", "ro.product.odm.model", "ro.product.marketname",
            "ro.tranos.version", "gsm.sim.state")
    props: dict[str, str] = {}
    # 走 _read_props：一次 getprop 就把六条全拿到，而且带 8 秒超时。
    # 以前是六条串行 dev.shell("getprop <key>")，每条默认 600 秒 socket
    # 超时 —— 插两台时只要有一台半死，/api/status 就整条挂住。
    if serial:
        try:
            all_props = _read_props(serial)
            props = {k: (all_props.get(k) or "").strip() for k in keys}
        except Exception:  # noqa: BLE001 —— 读不到当作未知，别拖垮状态接口
            props = {}
    if not any(props.values()):
        # 兜底也走 _probe_shell：能走到这里通常正是 transport 半死的时候，
        # 用 dev.shell() 的 600 秒 socket 超时会把状态接口彻底拖死。
        for k in keys:
            props[k] = _probe_shell(dev, f"getprop {k}")
    blob = " ".join(v for v in props.values() if v).upper()

    hit = next((m for m in NOTE_MODELS if m.upper() in blob), "")
    out = {
        "model": props.get("ro.product.model", ""),
        "device": props.get("ro.product.name") or props.get("ro.product.device", ""),
        "props": props,
        "is_note": bool(hit),
        "note_match": hit,
        "tranos_version": props.get("ro.tranos.version", ""),
        "has_sim": suggestions.has_sim(props.get("gsm.sim.state", "")),
        "is_17_1": bool(re.search(r"(?:^|[^0-9])17\.1(?:\.|$)",
                                 props.get("ro.tranos.version", ""), re.I)),
    }
    _model_info_cache[serial] = (now, out)
    return out


def _device_root(dev) -> dict:
    """检测设备是否 root（停电建议三张卡要求 root 版设备）。

    为什么需要它：`power_outage_warning` / `power_outage_saving` /
    `power_outage_restore` 要向 `com.transsion.tranradionet/.tce.TceService`
    发 action，该服务受 `signature|privileged` 的 `START_TCE_SERVICE` 保护，
    普通 `shell` 用户会被拒。以前是场景跑到一半才在 `_check_root()` 里抛错，
    白等一两分钟；现在开跑前就检测，前端把按钮置灰并小字提示。

    判据：`adb shell id` 输出里有 `uid=0`。实测 X6766 普通机是
    `uid=2000(shell)`；userdebug/eng 版或执行过 `adb root` 的才是 `uid=0(root)`。

    10 秒缓存，避免每 3~5 秒的状态轮询都跑一次 adb。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _root_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"is_root": None, "uid": ""}
    try:
        uid = _probe_shell(dev, "id")
        out["uid"] = uid[:80]
        if uid:
            # 只认开头的 uid=0（避免把 gid=0 之类误判成 root）
            head = uid.split(" ", 1)[0]
            out["is_root"] = head.startswith("uid=0")
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _root_cache[serial] = (now, out)
    return out


def _device_fans(dev) -> dict:
    """检测设备是否 FANS 版（国内火车/航班出行管线的总开关）。

    为什么需要它：出行卡里有一部分（待出行接驳卡、火车检票口卡、航班出行卡）
    走的是 **国内管线 TrainChinaUtils / FlightManager**，而 `EventManager.shouldRunChinaTrainPipeline()`
    的判据就是 `persist.sys.fans.support == "1"`。非 FANS ROM 上这条线整条不执行，
    卡片永远出不来 —— 与其跑一半才发现，不如开跑前就检测、前端把按钮置灰并写明原因。

    注意：真实链路入口已经改成「root 机自动 setprop 补齐」（trip_environment.
    ensure_fans_pipeline），这里读到的仍然是**跑之前的原始状态**，只用于给前端
    展示，不再作为能不能跑的唯一判据。

    判据：`getprop persist.sys.fans.support` 为 `"1"`。这正是
    FeedbackUtils.IS_FANS_ROM 读的同一个属性，与运行时行为一致。

    `is_fans` 为 `None` 表示读不到 —— 这时前端**不**拦，宁可放行也不误判。
    10 秒缓存，避免每 3~5 秒的状态轮询都跑一次 adb。
    """
    serial = getattr(dev, "serial", "") or ""
    now = time.time()
    hit = _fans_cache.get(serial)
    if hit and now - hit[0] < 10:
        return hit[1]
    out = {"is_fans": None, "prop": ""}
    try:
        prop = _probe_shell(dev, "getprop persist.sys.fans.support")
        out["prop"] = prop
        if prop != "":
            out["is_fans"] = prop == "1"
    except Exception:  # noqa: BLE001 —— 读不到就当未知，前端不拦
        pass
    _fans_cache[serial] = (now, out)
    return out


def _adb_devs() -> list[tuple[str, str]]:
    """实时设备列表 [(serial, state)]，state ∈ device / offline / unauthorized。

    每次都重新查 adb，不缓存——设备随时可能插拔/换机。
    列表为空且距上次自愈超过 10 秒时，先 start-server，再不行就 kill+start 恢复僵死的 adb。
    """
    global _last_adb_chase

    def _list() -> list[tuple[str, str]]:
        # 一条命令拿全表（见 _ADB_CLIENT 的注释）。以前的写法是遍历
        # device_list() 再逐台 get_state()：任何一台抛 AdbError（拔线瞬间、
        # transport 重注册的半秒里，列表里还可能留着上一个串号）都会被下面
        # 的 except 吞成「一台都没有」——插着两台同型号机时，用户看到的就是
        # 「未检测到设备…正在自动重连」。而且逐台往返的次数随设备数线性涨，
        # 状态接口每 3~5 秒就要问一次。
        try:
            return [(i.serial, i.state) for i in _ADB_CLIENT.list()]
        except Exception:
            return []

    devs = _list()
    if devs or time.time() - _last_adb_chase < 10:
        return devs
    _last_adb_chase = time.time()
    # 只做 start-server，绝不再 kill-server：一杀 adb server，所有 transport
    # 立刻消失，正在跑的场景会集体报 `device 'xxx' not found` 直接整场报废
    # （实际踩过：一轮 tick 到一半突然 AdbError: device not found）。
    # 运行中更不许自愈，等这一轮跑完再说。
    # 多设备并发下判据变成「任意一台在跑」：只要有场景在跑，自愈就可能把
    # 其它设备正在用的 transport 一并掐掉，所以照样不许动。
    if _any_running():
        return devs

    def _start(exe: str, env: dict | None = None) -> int:
        """起一次 daemon，返回进程返回码（0 = 成功）。"""
        try:
            return subprocess.run([exe, "start-server"], capture_output=True,
                                  timeout=15, env=env).returncode
        except Exception:
            return -1

    # 用解析出来的 adb 绝对路径：打包后 PATH 里没有 adb，只有资源目录里那份
    rc = _start(_ADB or "adb")
    if rc != 0:
        # 内置 adb 36.0.0 起 daemon 时必定写 `<TEMP>\adb.log`；某些机器上
        # 这个路径对 detached daemon 不可写（`cannot open adb.log: Permission
        # denied`），于是 daemon 直接退出，所有 adb 命令报 cannot connect to
        # daemon —— 设备明明插着却「检测不到」。
        # 判定不能用 Python 写文件（实测 Python 能写、adb 仍失败），只能用
        # 上面这次 start-server 的真实返回码，失败就换到应用目录旁再试一次。
        alt = runtime_paths.adb_temp_dir()
        if alt is not None:
            env = dict(os.environ)
            env["TMP"] = env["TEMP"] = str(alt)
            if _start(_ADB or "adb", env) == 0:
                # 后续 adbutils / phone_ctl 都继承本进程环境，保持一致
                os.environ["TMP"] = os.environ["TEMP"] = str(alt)
    return _list()


def _split_devices(devs: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """ADB 按 SN 寻址。先统计全部 transport，避免未授权或离线设备也占用同一 SN。"""
    conflicts = {sn: n for sn, n in Counter(sn for sn, _ in devs).items() if n > 1}
    return [(sn, st) for sn, st in devs if sn not in conflicts], conflicts


def _sn_warning(conflicts: dict[str, int]) -> str:
    if not conflicts:
        return ""
    groups = "、".join(f"{sn}（{n} 台）" for sn, n in conflicts.items())
    return (f"设备 SN 号重复：{groups}。工具无法区分这些手机。"
            "请先拔掉重复设备，只保留一台。需要同时使用时，请修改重复的 SN 号，"
            "确保每台手机的 SN 唯一，再重新连接。")


def get_device(serial: str | None = None) -> Device:
    """拿到某台设备的 Device 句柄。多设备下按串号各管各的。

    * 传了 serial：就要这台。它掉线/没授权**直接报错**，绝不悄悄换成别的机器 ——
      否则 A 设备的任务会跑到 B 设备上去。
    * 没传：沿用老语义 —— 前端指定的 _selected，失效则取第一台在线设备。

    句柄缓存在各自的 Session 里，同时把 adb 侧日志接到那台设备自己的事件流，
    这样日志不会串到别的设备上。
    """
    devs, conflicts = _split_devices(_adb_devs())
    good = [s for s, st in devs if st == "device"]
    want = str(serial or "").strip()
    if want in conflicts or (not want and conflicts and not good):
        raise UiError(_sn_warning(conflicts))
    if not good:
        if devs:
            first, st = devs[0]
            raise UiError(f"{_err_name(first)} 状态异常（{st}）：请在手机上点击「允许 USB 调试」，稍候自动重连。")
        raise UiError("未检测到设备。请确认：USB 已连接、已开启 USB 调试、并在手机弹窗点了「允许」。")
    if want and want not in good:
        st = dict(devs).get(want) or "offline"
        raise UiError(f"{_err_name(want)} 状态异常（{st}）：请在手机上点击「允许 USB 调试」，稍候自动重连。")
    if not want:
        want = _selected if (_selected and _selected in good) else good[0]
    sess = _session(want)
    if sess.dev is None or sess.dev.serial != want:
        sess.dev = Device(
            serial=want,
            log=lambda m, _sess=sess: _sess.emit({"t": "log", "no": 0, "msg": m}))
    return sess.dev


def _scenarios_json() -> list[dict]:
    """给前端的场景清单（去掉不可序列化的 module）。

    分组优先用场景自带的 group 字段；不写则沿用旧规则：
    festival_* 归入「节日祝福卡片」，其余日历类归入「重要日卡片」。
    这样以后新增 30+ 种卡片时，只要在 SCENARIOS 里写 group / retryable / icon
    就能直接出现在左侧目录里，前端不需要改代码。"""
    out = []
    for s in SCENARIOS:
        item = {k: s[k] for k in ("id", "title", "tag", "desc", "params", "specs")}
        # 机型不支持的场景仍然列在目录里（保留完整性），但带一句说明，
        # 前端据此在卡片上打标并禁用「一键运行」，免得白等两分钟。
        if s.get("unsupported_note"):
            item["unsupported_note"] = s["unsupported_note"]
        # 「未完成」和「此机型不支持」是两件事：前者是功能本身还没做出来
        # （目前没有这样的场景，视频省存储卡已实现），后者是这台机器跑不了。
        # 分开一个字段，前端才能用不同的措辞和颜色，也不必按机型实时置灰。
        if s.get("wip_note"):
            item["wip_note"] = s["wip_note"]
        item["group"] = s.get("group") or (
            "节日祝福卡片" if s["id"].startswith("festival_") else "重要日卡片")
        # 设备能力矩阵下发的声明式前置条件；前端结合 /api/status 的 caps 求值。
        # 不写进 SCENARIOS 原始项，避免把派生 UI 门禁混进目录数据快照。
        item["requirements"] = capabilities.requirements_for(s["id"])
        # 卡片运行所在的云环境（目录/舞台上的小字标注用）
        item["env"] = _scenario_env(s)
        item["retryable"] = bool(s.get("retryable", not s["id"].startswith("festival_")))
        # 频控元信息：前端据此说明「这张卡多久能再触发一次」，并在失败弹窗里
        # 说清「已经自动顺延了多久」。freq 为 None 的卡没有自动重试。
        _freq = freq_control.freq_of(s["id"])
        if _freq is not None and not (s["id"].startswith("train_") or s["id"] in ("flight_reminder", "baggage_carousel")):
            item["freq"] = {"unit": _freq[0], "step": _freq[1],
                            "max": _freq[2],
                            "label": freq_control.unit_label(_freq[0], _freq[1])}
        # 所有场景统一追加「触发语言」——共 25 张卡片，逐个写进 params 会漏，
        # 而且以后新增场景又要记得补。这里集中注入，参数校验那边也自动放行。
        keys = [p["key"] for p in item["params"]]
        if "locale" not in keys:
            item["params"] = list(item["params"]) + [dict(LOCALE_PARAM)]
        for opt in ("icon", "accent"):
            if s.get(opt):
                item[opt] = s[opt]
        out.append(item)
    return out


def _allowed_params(sce: dict, params: dict) -> dict:
    """只接受该场景声明过的参数；time 类型对应 hour + minute 两个键。

    offset_months 是前端「重新触发」专用参数（目标日期平移 N 个月）；
    retry 也是「重新触发」专用开关：卡片未触发后点重试时置 1，
    后端据此在跑卡片之前先 pm clear 两个原子服务；
    sce["hidden"] 是隐藏参数（如纪念日场景的 ev_value），不显示在表单里，
    但允许随请求下发，且缺失时填入默认值。"""
    keys: set[str] = set()
    numeric: dict[str, str] = {}   # key -> "int" / "float"，按声明的类型强制转
    for p in sce["params"]:
        if p["type"] == "time":
            keys.update(("hour", "minute"))
            numeric["hour"] = numeric["minute"] = "int"
        else:
            keys.add(p["key"])
            if p["type"] == "number":
                numeric[p["key"]] = "float" if isinstance(p.get("value"), float) else "int"
    keys.add("offset_months")
    numeric["offset_months"] = "int"
    keys.add("retry")
    keys.add("locale")     # 触发语言：跑之前把系统语言切过去
    keys.add("festival")   # 节日场景可指定单个节日（如 "duanwu"），留空遍历全部
    # 频控相关（_wire_freq_params 只注入给登记过频控的场景，但这里一律放行：
    # 老前端/脚本仍可能带着这两个键来，直接丢掉会让「第 2 次触发」静默失效）。
    keys.add("trigger_no")
    keys.add("auto_retry")
    if sce.get("id") == "smart_traffic":
        keys.difference_update({"trigger_no", "auto_retry"})
    hidden = sce.get("hidden", {})
    keys.update(hidden)
    out = {k: params[k] for k in keys if k in params}
    for k, v in hidden.items():
        out.setdefault(k, v)
    # 表单/接口拿到的一律是字符串，场景里却直接做 timedelta(days=...)、
    # range()、f"{x:02d}" 之类的数值运算，不在这里转就会炸
    # （实际踩过：TypeError: unsupported type for timedelta days component: str）。
    # 但 hour/minute 可能是 "9:30" 这种合并写法（场景里 _to_hm 负责拆），
    # 这种原样往下传，只有纯数字才在这里转。
    for k, kind in numeric.items():
        if k not in out:
            continue
        v = out[k]
        if isinstance(v, (int, float)):
            continue
        s = str(v).strip()
        if s == "":
            continue
        try:
            num = float(s)
        except ValueError:
            if k in ("hour", "minute"):
                continue          # 交给场景里的 _to_hm 拆
            raise UiError(f"参数 {k}={v!r} 不是合法数字")
        out[k] = int(num) if kind == "int" else num
    return out


