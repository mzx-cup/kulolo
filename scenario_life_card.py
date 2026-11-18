from __future__ import annotations

# 目标：导航卡 / 听歌卡 / 通用视频卡 / 通用音乐卡 / 喜马拉雅听书卡
#      5 个场景，中文卡片，真机出卡。
#
# 这五张卡走的是**同一条链路**：
#   发 AppSuggestEvent（app_list=[包名]）→ atomicbrain 的规则引擎把推荐列表
#   塞进 ExtraWrapper → 各 ability 依次判定 → 全过就 sendIntent 给桌面
#   → launcher3 的「智慧建议」小部件把卡渲染出来。
#
# 差异只在规则和前置条件上（都从 APK 里的 assets/rule/*.json 反编译读出来）：
#
#   card      rule  前置条件
#   navi      10057 高德已装 + 工作日 + 07-10 / 17-19 + 高德前台满 30 分钟
#   qqmusic   10023 QQ音乐已装 + 已连耳机 + 前台满 30 分钟 + 当前没在放歌
#   video     10102 白名单视频 App 之一 + 当天出卡 < 3 次 + 当前没在放视频
#   music     10043 白名单音乐 App 之一 + 没插耳机 + 当前没在放音频
#   audiobook 10056 喜马拉雅已装 + 前台满 30 分钟
#
# 五张卡还都带 country=CN（ability 29 CountryArea）和 language=zh
# （ability 63 Language）。真机出厂 OOBE 国家是 NG，所以不带 mock 就跑不出来。
#
# 两个反复踩过的坑（改这个模块前务必先看）：
#   1) brain 的 AppUsageCollector **只在 App 失焦时结算会话**。保持前台不切走
#      时 usage 一直是上一次结算的值，跳系统时间也刷不出来（实测 usage 完全
#      不动）。所以 _accumulate() 结尾必须发一次 HOME。
#   2) 发事件必须用 subprocess 传列表参数。在 pwsh 里内联 JSON 一定被引号层
#      破坏，报 `createTestEvent failed: Unterminated string`。

import argparse
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import card_probe
from phone_ctl import KEY_HOME, Device, UiError
from scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)

# ---------------------------------------------------------------- 卡片定义 --

# 共享盘（内网）路径：这几个 APK 都放在同一台文件服务器上，scenario_app_suggest
# 也用了同样的前缀。装不上时会被 _ensure_installed 报出来。
SHARE = r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk"

# 关键词都来自真机 dump 到的卡片文案（card_area_texts）。
# 注意：智能建议小部件的文案有**一轮延迟** —— 刚发完事件时读到的往往还是
# 上一张卡的文字。这里只用来「确认这张卡在」，找到即可，不做时序推断。
NAVI_KEYWORDS = ("查路线", "查地点", "附近充电桩", "去公司", "回家",
                 "高德地图", "Amap", "Navigate",
                 "الاتجاهات", "موقع", "محطات الشحن", "الذهاب إلى العمل", "المنزل")
QQMUSIC_KEYWORDS = ("已播歌曲", "最近播放", "我喜欢",
                    "Played songs", "Recently played", "I like",
                    "الأغاني المُشغَّلة", "تشغيل حديث", "المفضلة")
VIDEO_KEYWORDS = ("精彩视频", "为你推荐视频", "Watch videos", "Recommended videos",
                  "مقاطع فيديو", "فيديوهات موصى بها")
MUSIC_KEYWORDS = ("专属音乐", "为你推荐音乐", "Music for you", "Recommended music",
                  "موسيقى مخصصة", "موسيقى موصى بها")
AUDIOBOOK_KEYWORDS = ("最近订阅", "暂无已订阅的专辑", "发现专辑",
                      "Recently subscribed", "Discover albums",
                      "الاشتراكات الأخيرة", "اكتشف الألبومات")

# 卡片 key → 定义。main.py 的 hidden={"card": key} 就是从这里取。
CARDS: dict[str, dict] = {
    "navi": {
        "app": "com.autonavi.minimap",
        "label": "导航卡片（高德通勤）",
        "rule_id": "10057",
        # 最近 7 天前台时长门槛（分钟）。规则里 ability 26 是
        # extra={"day_limit":7,"time_limit":30}，判定用 usage > 30*60000。
        "need_usage_min": 30,
        "need_headset": False,
        # (start_h, start_m, end_h, end_m) * n：规则 10057 的 ability 2 是
        # RANGE ["07_00_00","10_00_00","17_00_00","19_00_00"]，两段窗口。
        "window": ((7, 0), (10, 0), (17, 0), (19, 0)),
        "weekday_only": True,
        "apk": None,
        "alt_apps": ("com.baidu.BaiduMap", "com.tencent.map"),
    },
    "qqmusic": {
        "app": "com.tencent.qqmusic",
        "label": "听歌卡片（QQ 音乐）",
        # 走「习惯」分支 10044，不走「耳机」分支 10023。
        # 10023 的 active_abilities=[18]，要发 HEADSET_PLUG 才评估，而且卡在
        # ability 19 AppUsagePeriod（"习惯使用时段"）—— 那个要跨天的真实使用
        # 历史，攒不够就是不出，测试机上没法速成。
        # 10044 的 active_abilities=[9]，和别的卡一样发 AppSuggestEvent 就评估，
        # 只要求 ability 26 的前台时长达标（实测 sb=9,13,18,22,26，前面全过）。
        "rule_id": "10044",
        "need_usage_min": 30,
        # 10044 的 ability 18 是 CONTAIN ["0"]，也就是**不插耳机**的那支。
        "need_headset": False,
        "trigger": "app",
        "window": None,
        "weekday_only": False,
        # 官方下载站的两个包（20.9.9.8 / APKPure 20.6.0.8）lib 全是 armeabi-v7a，
        # 64 位机器直接 INSTALL_FAILED_NO_MATCHING_ABIS。这个 arm64 包是从测试机上
        # `pm path com.tencent.qqmusic` 的 base.apk 原样 pull 出来的（161 个 .so
        # 全 arm64-v8a），包名与 versionCode 都没动，能装回去。
        "apk": f"{SHARE}\\QQMusic_20.9.5.8_arm64.apk",
        "alt_apps": (),
    },
    "video": {
        "app": "com.google.android.youtube",
        "label": "通用视频卡片",
        "rule_id": "10102",
        "need_usage_min": 0,
        "need_headset": False,
        "window": None,
        "weekday_only": False,
        "apk": None,
        # 规则里 ability 9 的白名单（app_rank=2，只看推荐列表前 2 个）。
        "alt_apps": ("com.google.android.videos", "com.instagram.android",
                     "com.ss.android.ugc.aweme", "tv.danmaku.bili"),
    },
    "music": {
        "app": "com.google.android.apps.youtube.music",
        "label": "通用音乐卡片",
        "rule_id": "10043",
        "need_usage_min": 0,
        "need_headset": False,
        "window": None,
        "weekday_only": False,
        "apk": None,
        "alt_apps": ("com.netease.cloudmusic", "com.kugou.android",
                     "com.kuwo.kwmusic"),
    },
    "audiobook": {
        "app": "com.ximalaya.ting.android",
        "label": "听书卡片（喜马拉雅）",
        "rule_id": "10056",
        "need_usage_min": 30,
        "need_headset": False,
        "window": None,
        "weekday_only": False,
        "apk": f"{SHARE}\\Ximalaya_android.apk",
        "alt_apps": (),
    },
}

CARD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "navi": NAVI_KEYWORDS,
    "qqmusic": QQMUSIC_KEYWORDS,
    "video": VIDEO_KEYWORDS,
    "music": MUSIC_KEYWORDS,
    "audiobook": AUDIOBOOK_KEYWORDS,
}

# 规则里两个通用前提。
CLOUD_PKG = "com.example.tpk.client"
CLOUD_ACTIVITY = "com.example.tpk.client/.CloudActivity"
BRAIN_PKG = "com.transsion.atomicbrain"
CORE_ACTION = "core.intent.action.DISPATCH_EVENT"
BRAIN_ACTION = "brain.intent.action.DISPATCH_EVENT"
BRAIN_COMPONENT = "com.transsion.atomicbrain/.debug.DebugService"

# 出卡后盯小部件的时长。卡片不是同步出来的，实测 5~20 秒都有可能。
CHECK_WINDOW_SEC = 20
# 发完事件到读日志之间的等待：规则判定在 TranThreadPool 里异步跑，日志会晚几秒。
LOG_SETTLE_SEC = 4.5

# 规则是靠 active_abilities 里那个能力的事件驱动的，发错事件等于没发。
_TRIGGER_LABEL = {
    "app": "AppSuggestEvent",
    "headset": "HEADSET_PLUG（插入耳机）",
}

# 兜底的 adb 路径。PATH 里没有 adb 是这台机器的常态，不能只依赖 "adb"。
ADB_CANDIDATES = (r"C:\Program Files\ADB\adb.exe", r"C:\adb\adb.exe")

XIMALAYA_OK_SIZES = (124973695,)

_RE_USAGE = re.compile(r"AppUsageTimeAbility: isAbilityMatch:usage=(\d+)")
_RE_NOT = re.compile(r"not match:sb=([\d,]*)\s+ruleId=(\d+)")
_RE_SEND = re.compile(r"sendIntent ruleId=(\d+)")
_RE_MATCH = re.compile(r"isRuleMatch AND match:sb=([\d,]*)\s+ruleId=(\d+)")
_RE_COUNTRY = re.compile(r"getCountry (?:mockCountry|oobeCountry)=(\w+)")


# ------------------------------------------------------------------ 底层 --

def _adb_bin() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for cand in ADB_CANDIDATES:
        if Path(cand).is_file():
            return cand
    return "adb"


def _adb(dev: Device, *args: str) -> tuple[int, str]:
    """直接调 adb（装包 / 临时命令用），返回 (rc, 合并输出)。"""
    try:
        p = subprocess.run(
            [_adb_bin(), "-s", dev.serial, *args],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=900,
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:  # noqa: BLE001 - 装包失败要把原因报给用户
        return 1, f"{type(exc).__name__}: {exc}"


def _pkg_installed(dev: Device, package: str) -> bool:
    return "package:" in dev.shell(f"pm path {package}")


def _abi_of(apk: Path) -> dict[str, int]:
    """数一个 APK 里 lib/<abi>/ 下有多少条 .so —— 用来在装之前判断 ABI 对不上。"""
    import zipfile

    counts: dict[str, int] = {}
    try:
        with zipfile.ZipFile(apk) as zf:
            for name in zf.namelist():
                m = re.match(r"lib/([^/]+)/.+", name)
                if m and name.endswith(".so"):
                    counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    except Exception:  # noqa: BLE001 - 只是预检，读不了就当没信息
        return {}
    return counts


def _device_abis(dev: Device) -> tuple[str, ...]:
    raw = dev.shell("getprop ro.product.cpu.abilist").strip()
    return tuple(x for x in raw.split(",") if x)


def _service_component(dev: Device) -> str | None:
    """找接收 DISPATCH_EVENT 的服务组件（隐式启动会 Not found，必须带 -n）。"""
    out = dev.shell(f"cmd package query-services --brief -a {CORE_ACTION}")
    for line in out.splitlines():
        line = line.strip()
        if re.fullmatch(r"[A-Za-z0-9_.]+/[\w.$]+", line):
            return line
    m = re.search(r"^\s*([A-Za-z0-9_.]+/[\w.$]+)\s*$", out, re.MULTILINE)
    return m.group(1) if m else None


def _dispatch_ok(out: str) -> bool:
    low = out.lower()
    if "error" in low or "exception" in low or "not found" in low:
        return False
    return "starting service" in low or "starting intent" in low or not out.strip()


def _dispatch(dev: Device, data_type: str, payload: dict | None) -> str:
    """投递一条 mock 事件。

    先走 TPK 的 RuleMockService（core 通道，带 -n），失败再退回 brain 自己的
    DebugService（brain 通道）。后者**只能 am start-service** —— DebugService
    不调 startForeground，用 start-foreground-service 会 5 秒后抛
    ForegroundServiceDidNotStartInTimeException。
    """
    data = json.dumps(payload or {}, separators=(",", ":"))
    comp = _service_component(dev)
    if comp:
        cmd = (
            f'am start-foreground-service --user 0 -n {comp} '
            f'-a "{CORE_ACTION}" '
            f'--es "data_type" "{data_type}" '
            f'--es "action_type" "listener" '
            f"--es \"json_data\" '{data}'"
        )
        out = dev.shell(cmd)
        if _dispatch_ok(out):
            return out
    cmd = (
        f'am start-service --user 0 -n {BRAIN_COMPONENT} '
        f'-a "{BRAIN_ACTION}" '
        f'--es "data_type" "{data_type}" '
        f"--es \"json_data\" '{data}'"
    )
    return dev.shell(cmd)


def _read_rule_logs(dev: Device) -> str:
    # Athena 那些行是埋点噪声，会把真正有用的规则日志挤掉。
    return dev.shell("logcat -d | grep 'TAB\\.' | grep -v Athena | tail -260")


def _fire_probe(dev: Device, app: str, rule_id: str,
                settle: float = LOG_SETTLE_SEC, trigger: str = "app") -> dict:
    """清日志 → 发驱动事件 → 读日志，返回这一轮的判定结果。

    trigger 决定发哪个事件来驱动规则评估 —— 规则里的 active_abilities 写的是
    哪个能力，就必须发对应的那个事件，否则 RuleManager 压根不会评估这条规则：
      app      AppSuggestEvent（ability 9，导航/视频/音乐/听书都靠它）
      headset  HEADSET_PLUG（ability 18，QQ 音乐 10023 只认这个）

    返回 {matched, usage, blocked, country, dispatch_ok, logs}：
      matched  规则整条通过（有 sendIntent/login conflictGroup 那条）
      usage    brain 自己统计的前台时长（毫秒），没有就 None
      blocked  没通过时 sb= 列表里最后一个能力编号（就是失败的那个）
    """
    dev.shell("logcat -c")
    if trigger == "headset":
        out = _dispatch(dev, "HEADSET_PLUG", {"state": 1, "type": 1})
    else:
        out = _dispatch(dev, "AppSuggestEvent", {"app_list": [app]})
    time.sleep(settle)
    logs = _read_rule_logs(dev)

    usage = None
    for m in _RE_USAGE.finditer(logs):
        val = int(m.group(1))
        usage = val if usage is None else max(usage, val)

    blocked = None
    for m in _RE_NOT.finditer(logs):
        if m.group(2) == rule_id:
            ids = [x for x in m.group(1).split(",") if x]
            # sb 里最后一个编号才是判定失败的那个，前面都是已经通过的。
            blocked = ids[-1] if ids else None

    matched = False
    for m in _RE_MATCH.finditer(logs):
        if m.group(2) == rule_id:
            matched = True
    if not matched and re.search(rf"sendIntent ruleId={rule_id}\b", logs):
        matched = True

    country = None
    for m in _RE_COUNTRY.finditer(logs):
        country = country or m.group(1)

    return {
        "matched": matched,
        "usage": usage,
        "blocked": blocked,
        "country": country,
        "dispatch_ok": _dispatch_ok(out),
        "logs": logs,
    }


# ------------------------------------------------------------ 前置条件 --

def _country_is_cn(dev: Device) -> bool:
    oobe = dev.shell("getprop persist.tr_oobe.country").strip()
    if oobe.upper() == "CN":
        return True
    # OOBE 国家不可写（setprop 会失败），但厂商留了调试页写 mock 国家码，
    # 这个值会被 DeviceInfoHelper.getCountry() 优先读走。
    probe = _fire_probe(dev, "com.autonavi.minimap", "10057", settle=2.5)
    return probe["country"] == "CN"


def ensure_country_cn(dev: Device, r: Runner) -> bool:
    """让 brain 看到的国家是 CN，否则五张卡全都过不了 ability 29。

    真机的 OOBE 国家读的是 ``persist.tr_oobe.country``（出厂 NG），该属性不可写；
    厂商在 com.example.tpk.client 的「调试功能」页留了 Mock 国家码入口，写进
    SharedPreferences（DEV_OPTIONS_PREFS_NAME），由 DeviceInfoHelper 优先读。
    关键：这个值有静态缓存，**写完必须重启 brain 进程**才会生效。
    """
    if _country_is_cn(dev):
        return True

    r.log("当前不是 CN（OOBE 国家与 mock 国家码都不是）—— 用厂商调试页设成 CN")
    # 这个页面默认横屏，转竖屏后控件更好点，也方便人工复核
    dev.shell("settings put system accelerometer_rotation 0")
    dev.shell("settings put system user_rotation 0")
    dev.shell(f"am start -n {CLOUD_ACTIVITY}")
    node = dev.wait_node(rid="et_mock_country", timeout=12)
    if node is None:
        r.log("警告：调试页里没找到 Mock国家码 输入框（rid=et_mock_country），跳过。"
              "这几张卡都带 CountryArea 条件，国家不是 CN 时不会出卡。")
        return False
    dev.tap_node(node)
    time.sleep(0.4)
    cur = (node.text or "").strip()
    if cur != "CN":
        dev.shell("input keyevent KEYCODE_MOVE_END")
        if cur:
            dev.shell("input keyevent " + " ".join(["67"] * len(cur)))
        dev.shell("input text CN")
        time.sleep(0.5)
    save = dev.wait_node(rid="btn_save_dev_options", timeout=8)
    if save is None:
        r.log("警告：调试页里没找到「设置MOCK属性」按钮，mock 国家码没写进去。")
        return False
    dev.tap_node(save)
    time.sleep(0.8)
    r.ok("mock 国家码已设为 CN（重启 brain 生效）")

    dev.shell(f"am force-stop {BRAIN_PKG}")
    time.sleep(6)
    dev.key(KEY_HOME)
    time.sleep(1.0)
    return True


def _ensure_installed(dev: Device, r: Runner, info: dict) -> str:
    """保证规则要的那个 App 在设备上，返回最终用的包名。"""
    app = info["app"]
    if _pkg_installed(dev, app):
        r.ok(f"已安装：{app}")
        return app

    for alt in info.get("alt_apps") or ():
        if _pkg_installed(dev, alt):
            r.log(f"{app} 没装，但白名单里的 {alt} 已装 —— 用它触发同一条规则")
            r.ok(f"改用 {alt}")
            return alt

    apk = info.get("apk")
    if not apk:
        raise UiError(
            f"{app} 没有安装，而且它不在可自动安装的清单里。"
            f"请先手动装好 {app} 再跑这个场景。"
        )
    path = Path(apk)
    if not path.is_file():
        raise UiError(f"安装包不在：{apk}（网络共享路径不可达？）")

    libs = _abi_of(path)
    dev_abis = _device_abis(dev)
    if libs and dev_abis and not (set(libs) & set(dev_abis)):
        raise UiError(
            f"{path.name} 的 native 库只有 {sorted(libs)}，"
            f"而这台设备的 ABI 是 {list(dev_abis)} —— 装不进去"
            f"（INSTALL_FAILED_NO_MATCHING_ABIS）。\n"
            f"规则要的是 {app}，换不到同包名的 64 位安装包时这张卡出不来。"
        )

    r.step(f"安装 {path.name}（{path.stat().st_size} 字节）")
    rc, out = _adb(dev, "install", "-r", "-t", "-d", str(path))
    if not _pkg_installed(dev, app):
        raise UiError(f"安装 {path.name} 失败（rc={rc}）：{out.strip()[:400]}")
    r.ok("安装成功")
    return app


def _in_window(info: dict, hour: int, minute: int) -> bool:
    win = info.get("window")
    if not win:
        return True
    cur = hour * 60 + minute
    for i in range(0, len(win), 2):
        start = win[i][0] * 60 + win[i][1]
        end = win[i + 1][0] * 60 + win[i + 1][1]
        if start <= cur <= end:
            return True
    return False


def _target_time(info: dict, hour, minute, dev: Device, r: Runner):
    """算出该把系统时间调到哪一天几点。

    要求是工作日、且落在规则的时间窗内；调用方给的时刻不满足时自动挪到
    当天第一个窗口的起点 + 30 分钟（留点余量，避免边界抖动）。
    """
    import datetime as dt

    today = device_date(dev)
    win = info.get("window")
    if win:
        pairs = [(win[i], win[i + 1]) for i in range(0, len(win), 2)]
        h, m = pairs[0][0][0], pairs[0][0][1] + 30
        if m >= 60:
            h, m = h + 1, m - 60
    else:
        now_h = hour if hour is not None else 12
        now_m = minute if minute is not None else 0
        h, m = now_h, now_m

    if hour is not None and minute is not None:
        want_h, want_m = int(hour), int(minute)
        if _in_window(info, want_h, want_m) and win:
            h, m = want_h, want_m
        elif not win:
            h, m = want_h, want_m
        else:
            r.log(f"给的 {want_h:02d}:{want_m:02d} 不在规则时间窗内，改用 {h:02d}:{m:02d}")

    day = today
    if info.get("weekday_only"):
        # 周一到周五（python 的 weekday：周一=0）
        for _ in range(8):
            if day.weekday() < 5:
                break
            day += dt.timedelta(days=1)
        if day != today:
            r.log(f"规则只认工作日，日期从 {today} 推到 {day}")
    return day, int(h), int(m)


def _accumulate(dev: Device, r: Runner, info: dict, usage_ms: int | None,
                accum_min: int = 0) -> int:
    """把目标 App 的前台时长攒到门槛之上，返回最后观察到的 usage。

    为什么不能跳系统时间：brain 的 AppUsageCollector 按**真实会话时长**累加，
    实测 set-time 之后 usage 完全不动。只能真等。

    为什么结尾要按 HOME：会话是在 App 失焦时结算的。保持前台不切走时，
    brain 里一直是上一次结算的旧值（实测卡在 19468 二十多分钟不动）。
    """
    need_ms = int(info.get("need_usage_min") or 0) * 60000
    if accum_min:
        seconds = accum_min * 60
    else:
        gap = max(0, need_ms - (usage_ms or 0))
        seconds = int(gap / 1000) + 90  # 多给 90 秒余量
    if seconds <= 0:
        return usage_ms or 0

    app = info["app"]
    r.step(f"保持 {app} 前台 {seconds // 60} 分 {seconds % 60} 秒（攒前台时长）")
    deadline = time.monotonic() + seconds
    relaunch = 0
    while True:
        r.check()
        left = deadline - time.monotonic()
        if left <= 0:
            break
        focus = dev.focus() or ""
        if app not in focus:
            if relaunch < 12:
                relaunch += 1
                dev.shell(
                    f"monkey -p {app} -c android.intent.category.LAUNCHER 1"
                )
                time.sleep(2.0)
        r.tick(max(1, int(round(left))))
        time.sleep(min(5.0, max(1.0, left)))

    # 关键：让 App 失焦，brain 才会结算这一轮会话。
    dev.key(KEY_HOME)
    time.sleep(1.5)
    r.ok("已回桌面（brain 在这时才结算前台会话）")

    probe = _fire_probe(dev, app, info["rule_id"])
    return probe["usage"] or 0


def _jump_next_day(dev: Device, r: Runner, info: dict, day, hh: int,
                   mm: int):
    """把系统日期往后推一天（能力 22 DayCount 是按自然日计数的）。

    规则里的 22 是 EQUAL "2"，日志里 ``value=2 count=0`` —— count 是当天已经
    出过几次。当天用满以后只能换一天，跳时间不会影响 usage（26 的
    day_limit=7 是滚动窗口，前一天的时长还算数）。
    """
    import datetime as dt

    nxt = day + dt.timedelta(days=1)
    if info.get("weekday_only"):
        for _ in range(8):
            if nxt.weekday() < 5:
                break
            nxt += dt.timedelta(days=1)
    r.step(f"当天出卡次数已满，系统日期推到 {nxt}")
    set_system_datetime(dev, r, nxt, hh, mm)
    return nxt


def _stop_playback(dev: Device, r: Runner) -> None:
    """能力 57 要求当前没有播放音视频；按暂停媒体键兜底。"""
    r.step("暂停当前播放（能力 57 要求没有在播）")
    dev.shell("input keyevent KEYCODE_MEDIA_PAUSE")
    time.sleep(1.0)
    dev.shell("input keyevent KEYCODE_MEDIA_STOP")


def _handle_blocker(dev: Device, r: Runner, info: dict, probe: dict,
                    day, hh: int, mm: int, accum_min: int) -> tuple:
    """针对这一轮的失败能力做对应的补救，返回 (day, did_something)。

    能力编号 → 处理方式（都在真机上踩过一遍）：
      9   推荐列表没被采纳 —— 换包名也没用，直接上报
      13  App 没装 —— 已在 _ensure_installed 里处理过
      18  耳机没连 —— 投 HEADSET_PLUG
      22  当天次数已满 —— 日期推到下一天
      26  前台时长不够 —— 保持前台攒时长（唯一必须真等的一步）
      29  国家不是 CN —— mock 国家码
      57  正在播放 —— 暂停
      63  语言不是中文 —— 上报
    """
    blocked = probe["blocked"]
    if blocked == "26":
        usage = probe["usage"] or 0
        need_ms = int(info.get("need_usage_min") or 0) * 60000
        if accum_min or usage < need_ms:
            _accumulate(dev, r, info, usage, accum_min)
            return day, True
        return day, False

    if blocked == "22":
        return _jump_next_day(dev, r, info, day, hh, mm), True

    if blocked == "18":
        # 两条分支方向相反，别发错：
        #   need_headset=True  → 规则要 CONTAIN ["1","2"]，得模拟插入
        #   need_headset=False → 规则要 CONTAIN ["0"]，得模拟拔出
        plugged = 1 if info.get("need_headset") else 0
        r.step(f"模拟{'插入' if plugged else '拔出'}耳机"
               f"（HEADSET_PLUG state={plugged} type=1）")
        out = _dispatch(dev, "HEADSET_PLUG", {"state": plugged, "type": 1})
        r.log(out.strip()[:160] or "（无输出）")
        time.sleep(1.5)
        return day, True

    if blocked == "29":
        ensure_country_cn(dev, r)
        return day, True

    if blocked == "57":
        _stop_playback(dev, r)
        return day, True

    return day, False


# --------------------------------------------------------------- 盯卡 --

def _card_visible(dev: Device, card: str, info: dict, r: Runner):
    keywords = CARD_KEYWORDS.get(card) or (info["app"],)
    hit = card_probe.find_card_fast(dev, keywords, log=r.log)
    if hit is not None:
        r.log(f"桌面已出现卡片：「{hit.text}」（关键词 {hit.keyword}）")
    return hit


def _watch_card(dev: Device, r: Runner, card: str, info: dict,
                window_sec: int = CHECK_WINDOW_SEC):
    deadline = time.monotonic() + window_sec
    while True:
        r.check()
        hit = _card_visible(dev, card, info, r)
        if hit is not None:
            return hit
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        r.tick(max(1, int(round(left))))
        if left > 1.2:
            time.sleep(min(0.4, left - 1.0))


def _brief_blocked(info: dict, blocked: str | None, probe: dict) -> str:
    """把「没出卡」翻译成人话：卡在哪个能力上、该怎么处理。"""
    if blocked is None:
        if not probe["dispatch_ok"]:
            return "事件没投递成功（RuleMockService 没起来），本机可能不是 Transsion 固件。"
        return "规则没有给出判定结果，日志里既没有 match 也没有 not match。"

    hints = {
        "9": "推荐列表没被采纳（AppSuggest 能力）—— 建议列表里的包名要精确等于规则白名单里的那个。",
        "13": "规则要求的 App 没装（AppInstallCheck）。",
        "18": "耳机状态不对（HeadsetPlug）—— 插耳机 / 蓝牙的分支要求不同。",
        "19": "App 使用时段不达标（AppUsagePeriod）。",
        "22": "今天已经出过这张卡了（DayCount，每天有次数上限）。",
        "26": "前台时长不够（AppUsageTime，要最近 7 天累计满 30 分钟）。",
        "29": "国家不是 CN（CountryArea）—— 需要 mock 国家码为 CN 并重启 brain。",
        "57": "当前正在播放音视频（MediaPlaying），要停下才出卡。",
        "63": "系统语言不是中文（Language）。",
    }
    return f"规则 {info['rule_id']} 卡在能力 {blocked}：{hints.get(blocked, '未知能力')}"


# ----------------------------------------------------------------- run --

def run(dev: Device | None = None, emit=None, *, card: str = "navi",
        hour=None, minute=None, wait_sec: int = CHECK_WINDOW_SEC,
        accum_min: int = 0, control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    if card not in CARDS:
        raise UiError(f"未知的卡片：{card}（可选：{', '.join(sorted(CARDS))}）")
    info = CARDS[card]

    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    result = {
        "card": card,
        "label": info["label"],
        "rule_id": info["rule_id"],
        "wait_sec": wait_sec,
        "app": info["app"],
    }

    app = _ensure_installed(dev, r, info)
    result["app"] = app
    result["app_installed"] = True

    result["mock_country"] = ensure_country_cn(dev, r)

    day, hh, mm = _target_time(info, hour, minute, dev, r)
    set_system_datetime(dev, r, day, hh, mm)
    result["time"] = f"{day} {hh:02d}:{mm:02d}"

    r.step("回桌面并保持亮屏")
    _prepare(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.6)
    dev.stayon(True)

    hit = None
    try:
        # 一条规则可能有多个能力同时不过，补救完要重发事件再看。
        # 实测最多碰到 2~3 个（22 + 26 最常见），给 4 轮足够。
        probe = {"matched": False, "blocked": None, "usage": None,
                 "country": None, "dispatch_ok": True, "logs": ""}
        for rnd in range(1, 5):
            r.step(f"发送 {_TRIGGER_LABEL[info.get('trigger', 'app')]}"
                   f"（规则 {info['rule_id']}）")
            probe = _fire_probe(dev, app, info["rule_id"],
                                trigger=info.get("trigger", "app"))
            result["country"] = probe["country"]
            result["usage_ms"] = probe["usage"]
            result["rule_matched"] = probe["matched"]
            result["tries"] = rnd
            if probe["matched"]:
                r.ok(f"规则 {info['rule_id']} 整条通过")
                break

            r.log(_brief_blocked(info, probe["blocked"], probe))
            day, did = _handle_blocker(dev, r, info, probe, day, hh, mm, accum_min)
            if not did:
                break
        else:
            r.step("补救后仍然没通过，重发一次做最后确认")
            probe = _fire_probe(dev, app, info["rule_id"],
                                trigger=info.get("trigger", "app"))
            result["rule_matched"] = probe["matched"]
            result["usage_ms"] = probe["usage"]

        result["time"] = f"{day} {hh:02d}:{mm:02d}"

        if not probe["matched"]:
            now = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
            raise UiError(
                f"{info['label']} 没出卡。\n"
                f"{_brief_blocked(info, probe['blocked'], probe)}\n"
                f"已用包名：{app}；规则：{info['rule_id']}；设备时间：{now}"
            )

        r.step(f"回桌面智慧建议小部件实时检查（{wait_sec} 秒）")
        hit = _watch_card(dev, r, card, info, wait_sec)
        if hit is not None:
            r.pre_hit = hit
            r.shot(info["label"])
            r.log(f"实时认到卡片「{hit.text}」，交给自动识别入库")

        # 无论有没有 pre_hit 都要走一次 r.confirm()：
        # 它会短路用 pre_hit 那张卡入库（截图 → 抠成透明圆角 → 存卡片库），
        # 也会把 confirmed_ok 写进 _confirm_state。少了这一步卡片库是空的。
        r.step("确认卡片是否出现")
        if not r.confirm():
            dev.shell("cmd statusbar expand-notifications")
            time.sleep(1.0)
            r.shot("通知栏")
            ok = r.confirm()
            dev.shell("cmd statusbar collapse")
            if not ok:
                raise UiError("规则已经通过，但桌面和通知栏都没确认到卡片。")
        ensure_home_before_confirm(dev, r)
        result["ok"] = True
        result["summary"] = (
            f"完成。规则 {info['rule_id']} 已通过，桌面智慧建议小部件应出现"
            f"{info['label']}。"
        )
    finally:
        dev.stayon(False)

    result["device_time_after"] = dev.shell(
        "date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="生活卡片场景（导航/听歌/视频/音乐/听书）")
    ap.add_argument("--card", default="navi", choices=sorted(CARDS))
    ap.add_argument("--serial", default=None, help="设备序列号（接了多台时必须指定）")
    ap.add_argument("--hour", type=int, default=None)
    ap.add_argument("--minute", type=int, default=None)
    ap.add_argument("--wait-sec", type=int, default=CHECK_WINDOW_SEC)
    ap.add_argument("--accum-min", type=int, default=0)
    args = ap.parse_args()
    try:
        out = run(emit=_cli_emit, dev=Device(serial=args.serial) if args.serial else None,
                  card=args.card, hour=args.hour,
                  minute=args.minute, wait_sec=args.wait_sec,
                  accum_min=args.accum_min)
    except UiError as exc:
        print(f"\n失败：{exc}")
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
