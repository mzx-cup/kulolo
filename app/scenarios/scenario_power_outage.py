"""停电预警卡（KPLC Power Outage Warning）触发场景。

对应 atomicbrain 规则 **64379**（`AITIPS_Power_outage_warning`，intent
`transsion.intent.aitips.AITIPS_Power_outage`），五个 ability：

  1  UnlockAbility          解锁触发
  2  TimeAbility            时间窗 08:00~23:59
  36 FirstUnlockAfterAbility 当天 8 点后首次解锁
  29 CountryAbility         国家必须 CONTAIN "KE"
  22 DayCountAbility        当天最多 1 次

**关键卡点：常住区（County Resident）**。卡片不是靠 GPS 定位出卡的，
`BlackoutIntent` 会向 `TceService.queryLocationSemantic(power_outage_alert)`
要一个「常住县城」，拿到 `KE-30/Nairobi` 才去 KPLC 接口按 `keywords=[Nairobi, KE-30]`
匹配次日停电公告。默认情况下国内测试机返回的是 `CN-CQ/重庆`，
于是请求 `area=重庆` → `no matched outage` → 永不出卡。

所以本场景必须先「注入常住区证据」：向 `com.transsion.tranradionet/.tce.TceService`
发调试 action（受 signature|privileged 的 START_TCE_SERVICE 保护，**必须 adb root**）：

  SET_COUNTRY_OVERRIDE country=ke
  RESET_COUNTY         scope=all
  INJECT_COUNTY_LOC    lat=-1.286389 lng=36.817223 time_ms=<EAT 23:00 epoch>  ×5 夜
  QUERY_COUNTY         business_id=power_outage_alert   ← 断言 recommend=KE-30

这套动作等价于共享盘上的 `设置常住区-0727.bat`，这里用纯 adb 实现，不依赖 PowerShell。

**两个隐蔽前提（都是真机踩出来的）**：

1. **夜间证据的日期必须相对「设备当前日期」**。`TceCountyResidentMgr` 只把最近
   几夜算进 resident 投票：同样是注入 `10-10~10-14` 这 5 夜，设备日期在
   `11-05` 时得到 `resident=null/NONE`（太旧，被 `cleanupExpiredGeoCache` 清掉），
   把设备时间拨到 `10-15` 后立刻变成 `resident=KE-30/HIGH`。所以**必须先设时间、
   再注入证据**，顺序反了在设备真实日期离目标日较远时必然失败。
2. **`dumpsys location` 里不能留着别的地方**。`resolveCounty` 会拿 last location
   反查地理，查到 `geocodeCountry=CN admin=Chong Qing Shi` 时直接判
   `COUNTY_RESOLVE_FAILED`（还会写 negative cache，后面几次查询都返回同一条），
   把 resident 证据整个丢弃。所以要先用 test provider 把 mock 定位打到内罗毕，
   再补一个 `time_ms=now` 的当前点位。

流程（用户 m08205 指定）：
  root 校验 → 保网络 → 时区内罗毕 → **先把时间设到目标日 11:49** →
  mock 定位到内罗毕 → 注入常住区 → pm clear 两个包 →
  息屏 60 秒 → 亮屏上滑解锁 → 等卡片出现

注意执行顺序：`pm clear com.transsion.atomicbrain` 会清掉「当天已触发次数」和
「今天是否已首次解锁」两个标记，所以 **pm clear 之后的那一次解锁必须留给 11:49**，
中间不能再自己去解锁亮屏。
"""
from __future__ import annotations

import datetime as _dt
import re
import sys
import time
from zoneinfo import ZoneInfo

from app.devices.phone_ctl import (
    KEY_HOME,
    KEY_WAKEUP,
    Device,
    UiError,
)

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.domain.kplc_api as kplc_api
import app.domain.kplc_site as kplc_site
import app.domain.tce_county as tce_county

from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _unlock_with_retries,
    _wait_screen_on,
    ensure_home_before_confirm,
    set_system_datetime,
)

TCE_COMPONENT = "com.transsion.tranradionet/.tce.TceService"
TCE_ACTION = "com.transsion.tranradionet.tce.action"
TCE_PKG = "com.transsion.tranradionet"

ATOMIC_PKG = "com.transsion.atomicbrain"
ATOMIC_CORE_PKG = "com.transsion.atomiccore"

TIMEZONE = "Africa/Nairobi"
COUNTRY = "KE"
BUSINESS_ID = "power_outage_alert"

# Nairobi CBD —— 与官方 设置常住区-0727.bat 一致
NAIROBI_LAT = -1.286389
NAIROBI_LNG = 36.817223
NIGHT_HOUR = 23
NIGHT_COUNT = 5

# 触发日期来源：
#   site   —— 现读 KPLC 官网 #powerschedule 最新一期公告（默认，2026-12-14 起）
#   manual —— 用下面这三个写死的值（只给「官网读不到但想手工指定某天」兜底）
#
# 为什么不再只靠写死日期：KPLC 只提前约 5 天发公告，规则 64379 又只在
# 「次日有内罗毕停电公告」时才出卡，写死的日期过几天必然失效，而失效时
# 设备上只表现为「等了 90 秒没出卡」，很难看出是日期过期了。
# 旧默认日 2026-12-01（次日 2026-12-02 有 NAIROBI REGION / SYOKIMAU 的公告）
# 留作 manual 兜底值。
DATE_SOURCE_SITE = "site"
DATE_SOURCE_MANUAL = "manual"
DEFAULT_YEAR = 2026
DEFAULT_MONTH = 12
DEFAULT_DAY = 1
# 规则 64379 拿这两个关键词去匹配公告（region/area/county 里有 WEAK 即够）
KPLC_KEYWORDS = ("Nairobi", "KE-30")
TRIGGER_HOUR = 11
TRIGGER_MIN = 49
OFF_SECONDS = 60

# 卡片文案（中/英/阿）—— 任一条命中即认为出卡
CARD_HINTS_ZH = ("停电预警", "请提前做好电力储备", "停电", "电力储备")
CARD_HINTS_EN = ("power outage", "power outage warning", "outage", "kplc",
                 "power supply", "electricity")
CARD_HINTS_AR = ("انقطاع التيار", "انقطاع الكهرباء", "الكهرباء", "الطاقة")

# 收口翻轮播用：三语拼一条，最具体的排前面（免得被泛词「停电」抢先命中别的卡）
CARD_KEYWORDS = CARD_HINTS_ZH + CARD_HINTS_EN + CARD_HINTS_AR

# ── 直投（mock）用的三语文案 ─────────────────────────────────────────────
#
# 键名照抄 TPK `pages/index.json` 里的 `@data/*`，与真机出卡的渲染字段一致：
#   tvTitle     大字标题（带闪电图标那一行）
#   tvDate      第二行「明天 / Tomorrow / غداً」
#   tvTimeRange 时间区间（阿语下会渲染成阿拉伯数字 + RTL 方向标记）
#   tvSubtitle  底部灰色说明
#   tvSource    数据来源（KPLC），真机卡片上不显示，但 TPK 里有这个位
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvTitle": "停电预警",
        "tvDate": "明天",
        "tvTimeRange": "09:00-17:00",
        "tvSubtitle": "请提前做好电力储备",
        "tvSource": "KPLC",
    },
    "en": {
        "tvTitle": "Power Outage Alert",
        "tvDate": "Tomorrow",
        "tvTimeRange": "09:00-17:00",
        "tvSubtitle": "Prepare backup power in advance",
        "tvSource": "KPLC",
    },
    "ar": {
        "tvTitle": "تحذير انقطاع التيار",
        "tvDate": "غداً",
        "tvTimeRange": "09:00-17:00",
        "tvSubtitle": "يرجى تجهيز مصدر طاقة احتياطي مسبقاً",
        "tvSource": "KPLC",
    },
}

# 直投后等卡片露面的时间
MOCK_WAIT_SEC = 25


def card_texts(lang: str) -> dict[str, str]:
    """取该语言的五段卡片文案，认不出的语言按英文出。"""
    return CARD_TEXTS.get(lang, CARD_TEXTS["en"])

WAIT_CARD_SEC = 90
# 常住区查询重试次数：刚注入完往往只拿到 CURRENT，要等地理编码回填才会变 RESIDENT
QUERY_RETRIES = 4


def _naive_epoch_ms(y: int, m: int, d: int, hour: int) -> int:
    """EAT（UTC+3，无夏令时）某天某点的 epoch 毫秒。"""
    tz = ZoneInfo(TIMEZONE)
    moment = _dt.datetime(y, m, d, hour, 0, 0, tzinfo=tz)
    return int(moment.timestamp() * 1000)


def _card_visible(nodes) -> str | None:
    """在控件树里找停电卡文案，返回命中的文本。"""
    for n in nodes:
        text = (n.text or "").strip()
        desc = (n.desc or "").strip()
        if not text and not desc:
            continue
        low = text.lower()
        low_desc = desc.lower()
        for hint in CARD_HINTS_ZH:
            if hint in text:
                return text
        for hint in CARD_HINTS_EN:
            if hint in low or hint in low_desc:
                return text or desc
        for hint in CARD_HINTS_AR:
            if hint in text:
                return text
    return None


def _card_dispatched(dev: Device) -> str | None:
    """卡片不一定在这一屏：桌面智慧建议是轮播，常被「早上好」「Premier League」等
    更高优先级卡片占到第一屏。所以除了看控件树，还要看卡片有没有被真正派发出去。

    日志特征（按出现先后）：
      TAB.BlackoutIntent: matchWarning 命中 → 说明 KPLC 有匹配的停电公告
      TACS-ExternalProvider: handleGetTpkPackage, serviceId: 64379 → 原子化把 TPK 下发
      TpkServiceCardProvider: displayMap: [...AITIPS_Power_outage...] → 进了轮播队列
      SuggestionServiceCard: ... AITIPS_Power_outage ... onShow → 已经展示过
    """
    out = dev.shell("logcat -d -s TAB.BlackoutIntent:D TpkServiceCardProvider:D "
                    "SuggestionServiceCard:I TACS-ExternalProvider:I")
    if not out.strip():
        return None
    hints = (
        # 最直接的证据：原子化按 64379 这个 serviceId 去取 TPK 包。
        # 这一行短、无歧义，优先用它，免得印出 remoteList 那种同时含
        # 好几张卡、看起来像别人出卡的整行日志。
        "handleGetTpkPackage, serviceId: 64379",
        "generateCardView loadView call: 0-transsion.intent.aitips.AITIPS_Power_outage",
        "onShow ServiceInfo(transsion.intent.aitips.AITIPS_Power_outage",
        "displayMap: [0-transsion.intent.aitips.AITIPS_Power_outage",
        "AITIPS_Power_outage",
    )
    for hint in hints:
        if hint in out:
            for line in out.splitlines():
                if hint in line:
                    return line.strip()[:180]
    return None


def _check_root(dev: Device, r: Runner) -> None:
    """TceService 受 START_TCE_SERVICE 保护，只有 root adbd 能发。"""
    r.step("检查设备是否 root")
    out = dev.shell("id").strip()
    if "uid=0(root)" not in out and "uid=0" not in out:
        raise UiError(
            "这张卡需要 root 版设备：向 TceService 注入常住区要求 START_TCE_SERVICE "
            f"（signature|privileged），普通 adb shell 会被拒绝。当前 `id` = {out[:120]!r}。"
            "请换 userdebug/eng 版本机型，或先执行 adb root。")
    r.ok("uid=0(root)")


def _ensure_network(dev: Device, r: Runner) -> None:
    r.step("确认设备联网（全程需要联网）")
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
        raise UiError("设备没有网络，停电卡要向 KPLC 接口拉停电公告，必须先联网。")
    r.ok("联网正常")


def _set_timezone(dev: Device, r: Runner) -> None:
    """改时区 + OOBE 国家。

    2026-11-21 实测：`setprop persist.sys.timezone` 在 uid=2000(shell) 下
    **直接被 SELinux 拒绝**（adb 侧报 `Failed to set property ... See dmesg`），
    读回永远是原值 —— 于是这里原本的「读回不一致就抛错」会让省电卡/恢复卡
    一点运行就失败。改用 `cmd alarm set-timezone`（走 AlarmManager 服务端
    接口，shell 有 `android.permission.SET_TIME_ZONE`，当场生效、实测可读回）。

    setprop 留作兜底：万一某些机型 `cmd alarm` 不可用，再试一次老路径。

    ⚠️ 这里会改掉**设备级**的时区 / OOBE 国家 / 自动设置时区。跑前必须先
    调 :func:`_snapshot_region` 存一份，跑完（含抛错/被停）用
    :func:`restore_region_after_run` 写回去 —— 否则跑一张停电卡就把整台设备
    搬到肯尼亚，之后 8 张 festival_* 在前端全部被置灰。
    """
    r.step(f"时区改到内罗毕（{TIMEZONE}）、国家改到 {COUNTRY}")
    dev.shell("settings put global auto_time_zone 0")
    dev.shell(f"setprop persist.tr_oobe.country {COUNTRY}")
    dev.shell(f"cmd alarm set-timezone {TIMEZONE}")
    time.sleep(0.8)
    tz = dev.shell("getprop persist.sys.timezone").strip()
    if tz != TIMEZONE:
        # 兜底：老的 setprop 路径（部分机型上 shell 反而有写权限）
        dev.shell(f"setprop persist.sys.timezone {TIMEZONE}")
        time.sleep(0.6)
        tz = dev.shell("getprop persist.sys.timezone").strip()
    country = dev.shell("getprop persist.tr_oobe.country").strip()
    if tz != TIMEZONE:
        raise UiError(
            f"时区设置失败：读回是 {tz!r}，期望 {TIMEZONE!r}。"
            "`cmd alarm set-timezone` 与 `setprop persist.sys.timezone` 都没生效，"
            "这台机器可能禁用了 shell 的 SET_TIME_ZONE 权限。")
    r.ok(f"timezone={tz} country={country}")


# 停电卡真实链路会改掉的**设备级**开关。改了不还原 = 污染后续所有卡，
# 所以跑前记一份、跑完（含失败/中断）原样写回，见 _restore_region。
REGION_PROPS = ("persist.sys.timezone", "persist.tr_oobe.country")


def _get_prop(dev: Device, name: str) -> str:
    try:
        return dev.shell(f"getprop {name}").strip()
    except Exception:  # noqa: BLE001 —— 读不到就当空，还原时跳过
        return ""


def _get_global(dev: Device, key: str) -> str:
    try:
        return dev.shell(f"settings get global {key}").strip()
    except Exception:  # noqa: BLE001
        return ""


def _set_prop(dev: Device, name: str, value: str) -> str:
    """尽力把属性写回 value，返回写后的读回值（失败时仍是原值）。

    value 为空时有讲究：`setprop name` 少一个参数会直接报错，所以显式补一个
    空串参数，把它设成空 —— 与「这条属性从没被写过」在 getprop 眼里等价。
    """
    cmd = f"setprop {name} {value}" if value else f"setprop {name} ''"
    try:
        dev.shell(cmd)
    except Exception:  # noqa: BLE001
        pass
    return _get_prop(dev, name)


def _snapshot_region(dev: Device) -> dict:
    """记下「时区 / OOBE 国家 / 自动设置时区」当前的值。"""
    snap: dict = {p: _get_prop(dev, p) for p in REGION_PROPS}
    snap["auto_time_zone"] = _get_global(dev, "auto_time_zone")
    return snap


def ensure_region_snapshot(dev: Device) -> dict:
    """只在本轮还没记过快照时记一份（重复调用不会覆盖跑前的值）。

    三张停电卡都在调 _set_timezone 之前调它；main.py 的 finally 再兜一次，
    这样即使某张卡自己忘了记、或者中途被看门狗掐掉，也能把设备搬回去。
    """
    key = _stash_key(dev)
    if key not in _REGION_STASH:
        _REGION_STASH[key] = _snapshot_region(dev)
    return _REGION_STASH[key]


def _restore_region(dev: Device, before: dict, r: Runner | None = None,
                    result: dict | None = None) -> dict:
    """把 _set_timezone 改过的三样东西还原成跑之前的样子。

    为什么必须还原
    --------------
    `_set_timezone` 干的是「把整台设备搬到肯尼亚」：

      * `cmd alarm set-timezone Africa/Nairobi` + `setprop persist.tr_oobe.country KE`
        —— 跑完之后 `main._device_country()` 一直读回 KE，前端 `oobe.ts` 的
        `countryBlocksFestivals()` 于是把 8 张 `festival_*` 全部置灰：跑一张停电卡
        就把一堆节日卡变成「跑不了」，而且界面上没有任何提示说这是上一张卡留下的；
      * `settings put global auto_time_zone 0` —— 自动设置时区被关掉，之后换时区
        （包括这里自己）都不会自动生效。

    这些以前都是「改了就走」。还原只记日志、**绝不抛异常**：收尾把已经成功的
    卡判成失败比留点时区脏数据还糟。返回 {ok, before, after} 供排查。
    """
    log = r.log if r is not None else (lambda _m: None)
    out: dict = {"ok": True, "before": dict(before), "after": {}}
    try:
        # ── 1. 时区 ────────────────────────────────────────────────
        tz_before = str(before.get("persist.sys.timezone") or "")
        if not tz_before:
            log("跑之前读不到设备时区，跳过时区还原")
        elif _get_prop(dev, "persist.sys.timezone") != tz_before:
            try:
                dev.shell(f"cmd alarm set-timezone {tz_before}")
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.6)
            if _get_prop(dev, "persist.sys.timezone") != tz_before:
                # 与 _set_timezone 同一套兜底：个别机型 cmd alarm 不通，setprop 反而行
                _set_prop(dev, "persist.sys.timezone", tz_before)
                time.sleep(0.4)
        tz_now = _get_prop(dev, "persist.sys.timezone")
        out["after"]["persist.sys.timezone"] = tz_now
        if tz_before and tz_now == tz_before:
            log(f"已还原设备时区：{tz_before}")
        elif tz_before:
            out["ok"] = False
            log(f"还原设备时区未生效：读回 {tz_now!r}，期望 {tz_before!r}；"
                f"可手动 adb shell cmd alarm set-timezone {tz_before}")

        # ── 2. OOBE 国家 ───────────────────────────────────────────
        country_before = str(before.get("persist.tr_oobe.country") or "")
        if _get_prop(dev, "persist.tr_oobe.country") != country_before:
            _set_prop(dev, "persist.tr_oobe.country", country_before)
            time.sleep(0.3)
        country_now = _get_prop(dev, "persist.tr_oobe.country")
        out["after"]["persist.tr_oobe.country"] = country_now
        if country_now == country_before:
            log(f"已还原 OOBE 国家：{country_before or '（原本为空）'}")
        else:
            out["ok"] = False
            log(f"还原 OOBE 国家未生效：读回 {country_now!r}，"
                f"期望 {country_before or '（原本为空）'!r}；"
                "这会让节日卡（festival_*）在前端被置灰")

        # ── 3. 自动设置时区 ────────────────────────────────────────
        atz_before = str(before.get("auto_time_zone") or "")
        if atz_before in ("0", "1"):
            if _get_global(dev, "auto_time_zone") != atz_before:
                try:
                    dev.shell(f"settings put global auto_time_zone {atz_before}")
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.3)
            atz_now = _get_global(dev, "auto_time_zone")
            out["after"]["auto_time_zone"] = atz_now
            if atz_now != atz_before:
                out["ok"] = False
                log(f"还原「自动设置时区」未生效：读回 {atz_now!r}，"
                    f"期望 {atz_before!r}")
    except Exception as exc:  # noqa: BLE001 —— 收尾绝不抛
        out["ok"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"
        log(f"还原设备时区/国家时出错（不影响本次结果）：{out['error']}")
    if result is not None:
        result["region_restored"] = out
    return out


# 跑前快照暂存：_set_timezone 是**全仓唯一**改设备时区/国家的地方，三张停电卡
# （预警 / 省电 / 恢复）都调它。快照就记在它动手之前那一刻，谁调的都能还原。
_REGION_STASH: dict[str, dict] = {}


def _stash_key(dev: Device) -> str:
    return str(getattr(dev, "serial", "") or "")


def restore_region_after_run(dev: Device, r: Runner | None = None,
                             result: dict | None = None) -> dict | None:
    """把本轮 _set_timezone 改掉的时区/国家/自动时区写回跑前值。

    幂等：快照取走即删，第二次调用直接返回 None（main.py 的 finally 和
    场景自己的 finally 都会调，先到的那个干活，后到的什么都不做）。
    没碰过时区（比如走的直投分支）同样返回 None，不产生日志噪声。
    """
    before = _REGION_STASH.pop(_stash_key(dev), None)
    if before is None:
        return None
    return _restore_region(dev, before, r, result)


def _tce(dev: Device, action: str, *extras: str) -> str:
    """向 TceService 发一条调试 action（需要 root，否则会被 START_TCE_SERVICE 挡住）。"""
    cmd = ["am", "startservice", "-n", TCE_COMPONENT, "-a", f"{TCE_ACTION}.{action}"]
    cmd.extend(extras)
    out = dev.shell(" ".join(cmd)).strip()
    if "START_TCE_SERVICE" in out:
        raise UiError(
            f"发 {action} 被 START_TCE_SERVICE 权限拒绝，adb 没有 root。原始输出：{out[:300]}")
    return out


def _mock_locate_nairobi(dev: Device, r: Runner) -> None:
    """把 test provider 的 mock 定位打到内罗毕，并确认 last location 已换过来。

    `resolveCounty` 遇到 last location 反查出的国家与 profile 不一致时，会直接
    判 COUNTY_RESOLVE_FAILED 并且丢弃 resident 证据，所以这一步不能省。
    """
    r.step("把 mock 定位打到内罗毕（避免 resolveCounty 反查到重庆）")
    dev.shell("appops set 2000 android:mock_location allow")
    dev.shell("cmd location providers remove-test-provider gps")
    out = dev.shell("cmd location providers add-test-provider gps "
                    "--supportsAltitude --supportsSpeed --supportsBearing")
    dev.shell(f"cmd location providers set-test-provider-location gps "
              f"--location {NAIROBI_LAT},{NAIROBI_LNG} --accuracy 5")
    dev.shell("cmd location providers set-test-provider-enabled gps true")
    time.sleep(1.5)

    last = ""
    for _ in range(6):
        last = dev.shell("dumpsys location | grep -m1 'last location'").strip()
        if "mock" in last and "gps" in last:
            break
        time.sleep(1.0)
    r.log(f"last location: {last[:160] or '（读不到）'}")
    if "mock" not in last:
        r.log("提示：mock 定位好像没生效，继续尝试（若常住区查询失败就是这里的问题）")
    else:
        r.ok(f"mock 定位 = {NAIROBI_LAT}, {NAIROBI_LNG}")
    if out and "Exception" in out:
        r.log(f"add-test-provider 返回：{out.strip()[:200]}")


def _inject_county(dev: Device, r: Runner, target: _dt.date) -> None:
    """灌 5 个内罗毕夜间证据，让 TceService 把常住区判成 KE-30/Nairobi。

    **前提：设备时间已经设到 target 当天**。`TceCountyResidentMgr` 只把「相对设备
    当前日期最近几夜」算进 resident 投票，设备日期离 target 太远时证据会被
    `cleanupExpiredGeoCache` 清掉，永远拿不到 resident。

    **为什么不能只靠 INJECT_COUNTY_LOC**：它只喂坐标，国家/县仍由 `resolveCounty`
    调 `android.location.Geocoder` 反查。X6765 的 GMS 没有登录账号，Geocoder 恒抛
    `UNAUTHENTICATED: Could not retrieve spatula header`，证据全被丢弃、QUERY 永远
    `NO_RECENT_LOCATION`。所以先用 tce_county.write_geo_cache() 把该坐标的
    `county_geo_*` 正缓存写进 MMKV —— resolveCounty 第一步就命中缓存、根本不调
    Geocoder，后面的夜间证据和当前点位再由管理器自己按正常流程落盘。
    """
    r.step("注入内罗毕常住区证据（等价于 设置常住区-0727.bat）")

    dev.shell(f"pm grant {TCE_PKG} android.permission.ACCESS_FINE_LOCATION")
    dev.shell(f"pm grant {TCE_PKG} android.permission.ACCESS_COARSE_LOCATION")
    dev.shell("settings put secure location_mode 3")
    dev.shell("cmd location set-location-enabled true")
    dev.shell("setprop log.tag.TceCountyResidentMgr DEBUG")
    dev.shell("setprop log.tag.TceService DEBUG")

    _tce(dev, "SET_COUNTRY_OVERRIDE", "--es", "country", COUNTRY.lower())
    time.sleep(1.5)
    _tce(dev, "RESET_COUNTY", "--es", "scope", "all")
    time.sleep(1.5)
    r.log("已清空历史证据与负缓存")

    # 正缓存必须在 RESET_COUNTY 之后写（scope=all 会连 county_geo_* 一起删）。
    tce_county.write_geo_cache(dev, r, lat=NAIROBI_LAT, lng=NAIROBI_LNG,
                               code="KE-30", name="Nairobi")
    # 写缓存时进程被 kill 过，RegionProfile 的 debug override 是进程内存态，得重设。
    _tce(dev, "SET_COUNTRY_OVERRIDE", "--es", "country", COUNTRY.lower())
    time.sleep(1.5)
    r.log(f"开始注入 {NIGHT_COUNT} 个夜间点位")

    # 目标日之前 1~5 天的 23:00 EAT（已完成的夜晚，不用未来时间）
    injected = 0
    for ago in range(NIGHT_COUNT, 0, -1):
        night = target - _dt.timedelta(days=ago)
        ms = _naive_epoch_ms(night.year, night.month, night.day, NIGHT_HOUR)
        _tce(dev, "INJECT_COUNTY_LOC",
             "--ef", "lat", str(NAIROBI_LAT),
             "--ef", "lng", str(NAIROBI_LNG),
             "--el", "time_ms", str(ms))
        injected += 1
        r.log(f"[{injected}/{NIGHT_COUNT}] {night.isoformat()} 23:00 EAT "
              f"({NAIROBI_LAT}, {NAIROBI_LNG})")
        time.sleep(3)

    # 再补一个「当前时刻」的点：DUMP 里 current points 为 0 时同样是
    # COUNTY_RESOLVE_FAILED，补一个 now 就能让 current 也指向内罗毕。
    now_ms = int(dev.shell("date +%s%3N").strip())
    _tce(dev, "INJECT_COUNTY_LOC",
         "--ef", "lat", str(NAIROBI_LAT),
         "--ef", "lng", str(NAIROBI_LNG),
         "--el", "time_ms", str(now_ms))
    r.log(f"补当前点位 time_ms={now_ms}")

    r.log("等待地理编码回填（10 秒）…")
    time.sleep(10)

    # DUMP 确认证据条数
    dev.shell("logcat -c")
    _tce(dev, "DUMP_COUNTY")
    time.sleep(3)
    dump_log = dev.shell("logcat -d -s TceCountyResidentMgr")
    m = re.search(r"DUMP: evidence dates=(\d+)", dump_log)
    nights = int(m.group(1)) if m else 0
    r.log(f"证据夜数 evidenceDates={nights}")
    mc = re.search(r"DUMP: current points=(\d+)", dump_log)
    if mc:
        r.log(f"当前点位数 current points={mc.group(1)}")
    if nights < NIGHT_COUNT:
        r.log(f"提示：只存下 {nights} 夜（期望 {NIGHT_COUNT}），"
              "可能是地理编码限流；继续尝试查询常住区")

    # QUERY 断言常住区。
    # 注意日志格式随系统版本不同：有的打 "QUERY_COUNTY result: TceLocationSemanticResult{...}"，
    # 有的只打 "sendResult: TceLocationSemanticResult{...}"（原子化自己查询时也会打），
    # 所以两种都认，只要拿到一条 KE 的语义结果就算过。
    #
    # 另外 resident 的判定要等地理编码回填完成，刚注入完经常只拿到 CURRENT；
    # 所以这里重试若干次，每次多等一会儿，别一次没中就放弃。
    line = ""
    query_log = ""
    for attempt in range(1, QUERY_RETRIES + 1):
        dev.shell("logcat -c")
        _tce(dev, "QUERY_COUNTY", "--es", "business_id", BUSINESS_ID)
        time.sleep(3.5)
        query_log = dev.shell("logcat -d -s TceCountyResidentMgr")
        line = ""
        for ln in query_log.splitlines():
            if "TceLocationSemanticResult{" in ln and "countryCode=KE" in ln:
                line = ln
                break
        if not line:
            for ln in query_log.splitlines():
                if "QUERY_COUNTY result" in ln or "TceLocationSemanticResult{" in ln:
                    line = ln
                    break
        if not line:
            r.log(f"[{attempt}/{QUERY_RETRIES}] 查询还没有任何结果，等 5 秒重试…")
            time.sleep(5)
            continue
        r.log(f"[{attempt}/{QUERY_RETRIES}] {line.strip()[:300]}")
        if "RESIDENT" in line and "KE-30" in line:
            r.ok("常住区 = KE-30 / Nairobi（RESIDENT）")
            return
        if attempt < QUERY_RETRIES:
            # 只拿到 CURRENT / UNKNOWN 时，补一个当前点位再等下一轮
            now_ms = int(dev.shell("date +%s%3N").strip())
            _tce(dev, "INJECT_COUNTY_LOC",
                 "--ef", "lat", str(NAIROBI_LAT),
                 "--ef", "lng", str(NAIROBI_LNG),
                 "--el", "time_ms", str(now_ms))
            r.log("还没到 RESIDENT，补一个当前点位，等 8 秒重试…")
            time.sleep(8)

    if not line:
        raise UiError(
            f"查询常住区 {QUERY_RETRIES} 次都没有任何结果，TceService 可能没起来。"
            f"logcat 尾部：{query_log[-400:]!r}")
    if "countryCode=KE" not in line:
        raise UiError(
            "常住区没有变成肯尼亚，停电卡会拿重庆去查 KPLC 公告、永远匹配不到。"
            "检查：①adb 是否有 root；②目标日是否已设到设备（证据日期必须相对设备当前日期）；"
            f"③常住区正缓存是否写成功（tce_county.write_geo_cache）。查询结果：{line.strip()[:300]}")
    raise UiError(
        f"常住区查询 {QUERY_RETRIES} 次仍不是 RESIDENT/KE-30。常见原因："
        "①设备时间没先设到目标日就注入证据（证据会被当成过期清掉）；"
        "②MMKV 正缓存没写进去或被 TceService 回写覆盖（看日志里的 TCE_MMKV_OK 和 MMKV 头）；"
        "③进程重启太慢，内罗毕坐标的夜间证据还没落盘。"
        f"查询结果：{line.strip()[:300]}")



def _clear_mock_location(dev: Device, r: Runner | None = None) -> None:
    """收尾：删掉测试 provider，并重开一次定位开关清掉缓存的 mock 坐标。

    顺序必须是先 `remove-test-provider`、再关再开（同 `scenario_cross_region`）：
    反了会让 gps provider 进入「不是 test provider」状态，最后一条 mock 坐标就
    永久留在 `dumpsys location` 里。
    """
    try:
        dev.shell("cmd location providers remove-test-provider gps")
        dev.shell("cmd location providers set-test-provider-enabled gps false")
        mode = dev.shell("settings get secure location_mode").strip()
        if mode and mode != "null":
            dev.shell("settings put secure location_mode 0")
            time.sleep(0.8)
            dev.shell(f"settings put secure location_mode {mode}")
            time.sleep(1.5)
        if r:
            r.log("已还原 mock 定位")
    except Exception as exc:                      # 收尾失败不影响结果
        if r:
            r.log(f"还原 mock 定位时出错（不影响卡片）：{exc}")


def _clear_atomic(dev: Device, r: Runner) -> None:
    """清原子化：重置「当天触发次数」和「今天首次解锁」两个标记。"""
    r.step("清理原子化模拟器（atomiccore + atomicbrain）")
    for pkg in (ATOMIC_CORE_PKG, ATOMIC_PKG):
        out = dev.shell(f"pm clear {pkg}").strip()
        if "Success" not in out:
            raise UiError(f"pm clear {pkg} 失败：{out[:300]}")
        r.log(f"pm clear {pkg} → Success")
    r.ok("两个包都已清空")
    time.sleep(1.5)


def _screen_off_wait(dev: Device, r: Runner, off_seconds: int) -> tuple[str, str]:
    """息屏等待；期间不碰手机，让 11:49 的那一次解锁成为当天首次解锁。"""
    r.step(f"息屏等待 {off_seconds} 秒")
    dev.key(KEY_HOME)
    time.sleep(0.5)
    dev.stayon(False)
    time.sleep(0.3)
    dev.key(223)                          # KEYCODE_SLEEP
    _wait_screen_on(dev, False, timeout=3.0)
    off_at = dev.shell("date '+%H:%M:%S'").strip()
    r.log(f"已息屏，当前 {off_at}")

    left = off_seconds
    while left > 0:
        r.check()
        step = min(5, left)
        r.tick(left)
        time.sleep(step)
        left -= step
    wake_at = dev.shell("date '+%H:%M:%S'").strip()
    r.log(f"等待结束，准备亮屏，当前 {wake_at}")
    return off_at, wake_at


def _wake_and_unlock(dev: Device, r: Runner, unlock_retries: int = 3) -> None:
    """亮屏 + 上滑解锁 —— 这一步就是规则里的「当天 8 点后首次解锁」。"""
    r.step("亮屏并上滑解锁")
    # 清一次日志，后面判断「卡片有没有派发」时才不会被上一次的日志骗到
    dev.shell("logcat -c")
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=4.0)
    time.sleep(1.5)
    _unlock_with_retries(dev, r, unlock_retries)
    dev.stayon(True)
    time.sleep(1.0)
    ensure_home_before_confirm(dev, r)
    r.shot("解锁后桌面")


def _measure_card(nodes, r: Runner) -> bool:
    """把当前屏上那张停电卡量成 `r.pre_hit`（带 box），返回是否量到了。

    为什么需要：入库（截图 → 抠图 → card_gallery.record）全在
    main.py:_confirm_impl 里，它靠 `r.pre_hit` 短路；不给 pre_hit 的话
    它会自己重扫 90 秒，扫不到就判「没出卡」。见 AGENTS.md §7
    「认到卡 ≠ 已入库」。

    `_card_visible` 是在**整棵控件树**里找文案，量不到框；这里改用
    card_probe 的小部件框 + 框内文案重新匹配一次，只有真的落在智慧建议
    小部件里、且量到了卡片本体框才设 pre_hit。量不到就**不设** ——
    宁可让 _confirm_impl 自己重扫，也不能把桌面上别的位置的「停电」二字
    当成卡片框裁出一张错图。
    """
    try:
        widget = card_probe.find_widget(nodes)
        if widget is None:
            r.log("没在控件树里找到智慧建议小部件，本轮不设 pre_hit（交给确认环节重扫）")
            return False
        texts = card_probe.card_area_texts(nodes, widget)
        matched = card_probe.match_any(texts, CARD_KEYWORDS)
        if not matched:
            r.log("小部件区域里没有停电卡文案，本轮不设 pre_hit（交给确认环节重扫）")
            return False
        raw, kw = matched
        box = card_probe.card_box(nodes, widget)
        if box is None:
            r.log("量不到卡片本体框，本轮不设 pre_hit（入库必须有框，否则会存成整屏图）")
            return False
        r.pre_hit = card_probe.CardHit(where="home", text=raw, keyword=kw,
                                       texts=list(texts), box=box)
        r.log(f"已量到卡片框 {box}，命中「{raw}」（关键词 {kw}），确认环节直接入库不重扫")
        return True
    except Exception as exc:  # noqa: BLE001 —— 量框失败不该让整轮白跑
        r.log(f"量卡片框失败（不设 pre_hit，交给确认环节重扫）：{exc}")
        return False


def _wait_card(dev: Device, r: Runner, wait_sec: int) -> str | None:
    """解锁后等卡片渲染。

    实测中文桌面 25 秒就换卡；英语/阿拉伯语下这张卡的优先级不如
    「早上好」「Premier League」，可能一直不在第一屏 —— 所以除了看
    控件树，还查 logcat 里卡片是否已经派发（那样也算触发成功）。

    命中且量到框时会顺手设 `r.pre_hit`（见 `_measure_card`），这样
    run() 结尾才能真的把卡片存进卡片库。
    """
    r.step("等待停电预警卡片出现")
    start = time.time()
    hit = None
    while time.time() - start < wait_sec:
        r.check()
        elapsed = int(time.time() - start)
        try:
            nodes = dev.dump()
        except UiError:
            time.sleep(2.0)
            continue
        found = _card_visible(nodes)
        if found:
            hit = found
            r.log(f"第 {elapsed} 秒在桌面命中：「{found}」，控件 {len(nodes)} 个")
            _measure_card(nodes, r)
            break
        if elapsed >= 12:
            dispatched = _card_dispatched(dev)
            if dispatched:
                hit = "已派发到智慧建议轮播（未在第一屏）"
                r.log(f"第 {elapsed} 秒卡片已派发：{dispatched}")
                break
        if elapsed and elapsed % 10 == 0:
            r.log(f"第 {elapsed} 秒还没有停电卡（控件 {len(nodes)} 个）")
        time.sleep(2.0)
    r.shot("停电预警卡片")
    return hit


def _run_mock(dev: Device, r: Runner, *, target: _dt.date, hour: int, minute: int,
              wait_sec: int) -> dict:
    """主路：跳过规则引擎，直接把停电卡投给 TACS。

    不用 root、不用常住区、不用 KPLC 公告、不用息屏解锁 —— 这条路上
    唯一可能失败的是 `am start-service` 本身（宿主没有 MOCK 入口），
    所以成功率接近 100%。走哪条通道由 `card_inject.resolve_channel` 挑。
    """
    lang = card_inject.device_lang(dev)
    texts = card_texts(lang)
    r.step(f"清掉原子化缓存（当前语言 {lang}）")
    card_inject.clear_atomic(dev, r)

    r.step(f"把系统时间调到 {target.isoformat()} {int(hour):02d}:{int(minute):02d}")
    set_system_datetime(dev, r, target, int(hour), int(minute))
    r.ok(f"设备时间 {dev.shell('date \"+%Y-%m-%d %H:%M:%S %Z\"').strip()}")

    r.step("直投停电预警卡片（MockIntentEvent → TACS）")
    out = card_inject.inject(dev, r, card_inject.INTENT_OUTAGE, texts, tag="outage")
    if not card_inject.dispatch_ok(out):
        raise UiError(card_inject.dispatch_error(out))
    r.ok("已投递 intent")

    texts_found, kw_found, box = card_inject.wait_card(
        dev, r, card_inject.INTENT_OUTAGE, CARD_KEYWORDS,
        wait_sec=min(int(wait_sec), MOCK_WAIT_SEC), shot_tag="停电预警卡片")
    if texts_found is None:
        raise UiError(
            "直投的 intent 被接住了，但桌面上没滑出卡片。"
            "常见原因：①小部件被别的高优先级卡占满（先 pm clear launcher3 + "
            "atomicbrain 再来）；②当前语言不在中/英/阿三语里，文案对不上。")
    # 把命中的画面交回给确认环节，别让它再重扫一遍（重扫会把已经露出来的
    # 卡划走、最后判成「没出卡」）。box 为 None（只在日志里证明派发了）时
    # 不设 —— 没有框就裁不出素材，硬设会让确认环节拿整屏截图去入库。
    if box is not None:
        r.pre_hit = card_probe.CardHit(
            where="home", text=texts_found, keyword=kw_found or "",
            texts=[t for t in (texts_found or "").split(" / ") if t], box=box)
    return {
        "card_texts": (texts_found,),
        "card_keyword": kw_found or "",
        "card_box": box,
        "lang": lang,
        "path": "mock",
        "dispatch": out,
        "_texts": texts,
    }


def _resolve_target_date(r: Runner, *, source: str,
                        year: int, month: int, day: int,
                        today: _dt.date | None = None) -> tuple[_dt.date, dict]:
    """定触发日。返回（触发日, 附加信息；manual 时附加信息为空 dict）。

    site：读 KPLC 官网 #powerschedule 最新一期公告 PDF → 取 NAIROBI REGION 的
    停电日 → 触发日 = 停电日 − 1 天（规则 64379 匹配的是「次日」公告）。
    候选日还要过一遍设备侧 kplc_api（atomicbrain 自己拉的就是这个接口），
    免得官网有、接口里却还没有那条公告，白等 90 秒。

    读不到官网**不静默退回写死日期**：写死的日子早就过期了，静默退回只会
    变成「等了 90 秒没出卡」，看不出是日期问题。要手工指定请显式选 manual。
    """
    if source == DATE_SOURCE_MANUAL:
        try:
            return _dt.date(int(year), int(month), int(day)), {}
        except ValueError as exc:
            raise UiError(f"触发日期不合法：{year}-{month}-{day}（{exc}）") from exc
    if source != DATE_SOURCE_SITE:
        raise UiError(f"未知日期来源 {source!r}，只能是 site / manual")

    r.step("读 KPLC 官网 #powerschedule 最新一期公告")
    try:
        entries, notice = kplc_site.fetch_entries()
    except kplc_site.KplcSiteError as exc:
        raise UiError(
            f"读 KPLC 官网失败：{exc}\n"
            "官网读不到时不会偷偷退回写死日期（那个日子早就过期了）。"
            "确认这台机器能上 https://www.kplc.co.ke/customer-support 后重试，"
            "或把「日期来源」改成「手工指定」自己填触发日。") from exc
    r.ok(f"公告发布于 {notice.published}，共 {len(entries)} 条停电条目：{notice.url}")

    cache: dict[_dt.date, bool] = {}

    def accept(day: _dt.date) -> bool:
        """设备侧 kplc_api 里这天有没有能匹配上 Nairobi/KE-30 的公告。"""
        if day not in cache:
            try:
                items = kplc_api.fetch(day)
            except Exception as exc:  # noqa: BLE001 - 接口抖动不该炸掉整个场景
                r.log(f"kplc_api 查 {day.isoformat()} 失败：{exc}（这天按不可用处理）")
                cache[day] = False
            else:
                hit = kplc_api.matches(items, day, KPLC_KEYWORDS)
                cache[day] = bool(hit)
                if hit:
                    r.log(f"kplc_api {day.isoformat()}：{kplc_api.describe(items, day, KPLC_KEYWORDS)}")
        return cache[day]

    try:
        sug = kplc_site.suggest(entries, notice, today=today, accept=accept)
    except kplc_site.KplcSiteError as exc:
        raise UiError(f"官网公告里挑不出可用的内罗毕停电日：{exc}") from exc
    r.ok(f"停电日 {sug.outage_date.isoformat()}（{sug.area} {sug.time_range}）"
         f" → 触发日 {sug.trigger_date.isoformat()}")
    return sug.trigger_date, {
        "date_source": DATE_SOURCE_SITE,
        "kplc_outage_date": sug.outage_date.isoformat(),
        "kplc_area": sug.area,
        "kplc_time_range": sug.time_range,
        "kplc_notice_url": sug.notice_url,
        "kplc_notice_published": sug.published,
    }


def run(dev: Device | None = None, emit=None, *,
        date_source: str = DATE_SOURCE_SITE,
        year: int = DEFAULT_YEAR, month: int = DEFAULT_MONTH, day: int = DEFAULT_DAY,
        hour: int = TRIGGER_HOUR, minute: int = TRIGGER_MIN,
        off_sec: int = OFF_SECONDS, wait_sec: int = WAIT_CARD_SEC,
        unlock_retries: int = 3, mode: str = "real",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    if mode not in ("auto", "mock", "real"):
        raise UiError(f"未知触发方式 {mode!r}，只能是 real / mock")
    if mode == "auto":
        # 旧版的 auto 会在没有 root、或真实链路没出卡时静默改走 MockIntentEvent 直投，
        # 出来的卡看着一模一样但没有走规则引擎，排查时极难分辨。现在一律按 real 处理。
        r.log("mode=auto 已废弃：不再自动转直投，按 real（只走真实链路）处理")
        mode = "real"
    if not (10 <= off_sec <= 300):
        raise UiError("off_sec（息屏等待）必须在 10~300 秒之间")
    if not (20 <= wait_sec <= 240):
        raise UiError("wait_sec（等卡片）必须在 20~240 秒之间")
    if not (0 <= hour <= 23 and 8 <= hour <= 23):
        raise UiError("触发小时必须在 8~23 之间（规则 64379 的时间窗是 08:00~23:59）")

    # 日期放在动设备之前定：官网读不到就早失败，别把设备时间/时区改完才发现
    target, date_info = _resolve_target_date(r, source=date_source,
                                              year=year, month=month, day=day)

    result = {
        "target_date": target.isoformat(),
        "trigger_at": f"{int(hour):02d}:{int(minute):02d}",
        "off_sec": int(off_sec),
        "wait_sec": int(wait_sec),
        "timezone": TIMEZONE,
        "country": COUNTRY,
        "mode": mode,
        "date_source": date_source,
        **date_info,
    }

    # ── mock 直投（只有显式选 mock 才走，真实链路绝不降级到这里）──
    if mode == "mock":
        mock = _run_mock(dev, r, target=target, hour=int(hour),
                         minute=int(minute), wait_sec=int(wait_sec))
    else:
        # ── 真实链路（需要 root，且要常住区 / KPLC 公告都对得上）──
        # 这里不再有「没 root 就直投」的兜底：直投出来的卡和真实链路长得一样，
        # 一旦静默降级，用户看到 ok 却根本没验证规则引擎。
        _check_root(dev, r)
        mock = None
        _ensure_network(dev, r)
        # 跑之前先记下「时区 / OOBE 国家 / 自动设置时区」，跑完（含中途抛错）
        # 原样写回。这三样是**设备级**开关，改了不还原会连累后面所有按国家
        # 判能力的卡：8 张 festival_* 靠 persist.tr_oobe.country=CN 才放行，
        # 跑一张停电卡就全被前端置灰，而界面上看不出这是上一张卡留下的。
        region_before = ensure_region_snapshot(dev)
        r.log(f"设备原时区 {region_before.get('persist.sys.timezone') or '未知'}、"
              f"原 OOBE 国家 {region_before.get('persist.tr_oobe.country') or '（空）'}；"
              "跑完会原样写回")
        hit = None
        try:
            _set_timezone(dev, r)

            # 先把自己解锁回桌面，否则 pm clear 后的第一次解锁会被这次用掉
            r.step("先解锁回桌面（把「首次解锁」留给真正的触发）")
            dev.stayon(True)
            dev.key(KEY_WAKEUP)
            time.sleep(1.0)
            if dev.locked():
                _unlock_with_retries(dev, r, unlock_retries)
            dev.key(KEY_HOME)
            time.sleep(1.0)
            r.ok("已在桌面")

            # 顺序很关键：TceCountyResidentMgr 只把「相对设备当前日期最近几夜」
            # 算进 resident 投票，所以必须先把时间拨到目标日，再注入那 5 个夜晚。
            r.step(f"把系统时间调到 {target.isoformat()} {int(hour):02d}:{int(minute):02d}")
            set_system_datetime(dev, r, target, int(hour), int(minute))
            now = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
            r.ok(f"设备时间 {now}")

            _mock_locate_nairobi(dev, r)
            _inject_county(dev, r, target)
            _clear_atomic(dev, r)

            off_at, wake_at = _screen_off_wait(dev, r, int(off_sec))
            result["screen_off_at"] = off_at
            result["screen_on_at"] = wake_at

            _wake_and_unlock(dev, r, unlock_retries)
            hit = _wait_card(dev, r, int(wait_sec))
            result["card_text"] = hit
        finally:
            # mock 定位不能留在设备上（会污染后续所有定位相关的卡片）
            _clear_mock_location(dev, r)
            # 时区/国家同理，而且它们影响的是「这张设备能不能跑节日卡」，
            # 比定位更隐蔽。放在 finally 里：中途 raise（没网、没权限、
            # 用户点结束）也要把设备搬回原来的国家。
            restore_region_after_run(dev, r, result)

        if hit:
            mock = {"card_texts": (hit,), "card_box": None,
                    "lang": card_inject.device_lang(dev),
                    "path": "real", "_texts": {}}
        else:
            # 不再转直投。直投只能证明「卡片渲染没问题」，证明不了规则链路，
            # 混在一起会让「真实触发到底通没通」永远说不清。
            raise UiError(
                f"真实链路等了 {int(wait_sec)} 秒没看到卡片。"
                "直投兜底已关闭（mode=mock 才能直投）。逐项检查："
                "①常住区是否 RESIDENT/KE-30（看上面 QUERY_COUNTY 的结果）；"
                f"②{target.isoformat()} 次日 KPLC 是否有该地区公告；"
                "③当天是否已经出过这张卡（规则 22 每天最多 1 次，需 pm clear 重置）；"
                "④原子化是否被 clear 后正常拉起。")

    result["path"] = mock.get("path", "mock")
    result["lang"] = mock.get("lang", "")
    if mock.get("card_box"):
        result["card_box"] = mock["card_box"]

    r.step("确认智慧建议卡片")
    ensure_home_before_confirm(dev, r)
    # 入库（截图 → 抠图 → card_gallery.record）全在 main.py:_confirm_impl 里，
    # 它靠 r.pre_hit 短路。以前这里是 `if mock.get("card_texts"): ok = True`
    # 直接跳过，结果就是「报成功但卡片库里没有实拍图」
    # （AGENTS.md §7「认到卡 ≠ 已入库」，X6765 上一轮就是这样）。
    #
    # 三种情况分开处理，别把「没入库」判成「没出卡」：
    #   ① 量到框（pre_hit 已设）→ 必须走 confirm，让它截图入库；
    #   ② 没量到框但认到了卡（多半是卡片只在 logcat 里派发了、不在轮播第一屏）
    #      → **不要**再 confirm：它会重扫 90 秒、期间还会 pm clear 桌面，把已经
    #      跑出来的现场清掉，最后必然 False。这里直接按出卡成功结算并记一笔；
    #   ③ 什么都没认到 → 走 confirm（保留原来「没出卡就失败」的判定）。
    confirmed = False
    if r.confirm_fn is None:
        # 命令行直跑没有 confirm_fn 时 Runner.confirm() 恒 True，不能拿它当
        # 成功依据，只能看场景自己有没有认到卡。见 README「假成功」一节。
        ok = bool(mock.get("card_texts"))
    elif r.pre_hit is not None or not mock.get("card_texts"):
        confirmed = bool(r.confirm())
        ok = bool(mock.get("card_texts")) or confirmed
    else:
        r.log("卡片已认到但没量到卡片框（多半是不在轮播第一屏），本轮不重扫、"
              "也不入库；按出卡成功结算")
        ok = True
    result["confirmed"] = confirmed
    if not ok:
        raise UiError(
            f"等了 {int(wait_sec)} 秒，既没在桌面看到停电预警卡片，"
            "日志里也没有派发记录。"
            "常见原因：①常住区没变成 KE-30（看上面 QUERY_COUNTY 的结果）；"
            f"②{target.isoformat()} 次日 KPLC 没有该地区的停电公告；"
            "③当天已经出过这张卡（规则 22 每天最多 1 次，pm clear 才能重置）；"
            "④直投通道也不可用（新固件裁掉了 .debug.DebugService，得靠 DemoHost 的"
            " .RuleMockService，缺包会自动从共享盘装，看下面 throw 的通道探测结果）。")
    shown = (mock.get("card_texts") or ("人工确认",))[0]
    r.ok(f"已确认停电预警卡片：{shown}")

    dev.stayon(False)
    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S %Z'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。时区 {TIMEZONE}、触发日 {target.isoformat()} {int(hour):02d}:{int(minute):02d}"
        + (f"（取自 KPLC 官网：{result['kplc_outage_date']} {result['kplc_area']} 停电）"
           if date_source == DATE_SOURCE_SITE else "（手工指定）")
        + f"，路径 = {result['path']}"
        + ("（直投 MockIntentEvent → TACS，绕开规则引擎与 KPLC 公告）"
           if result["path"] == "mock" else "（真实链路：常住区 KE-30 + KPLC 公告匹配）")
        + f"，语言 = {result['lang']}，桌面智慧建议出现停电预警卡片。")
    return result


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="停电预警卡片")
    ap.add_argument("mode_pos", nargs="?", default="", help="（兼容旧用法）auto/mock/real")
    ap.add_argument("--mode", default="", choices=["", "auto", "mock", "real"])
    ap.add_argument("--off-sec", type=int, default=OFF_SECONDS)
    ap.add_argument("--wait-sec", type=int, default=WAIT_CARD_SEC)
    ap.add_argument("--date-source", default=DATE_SOURCE_SITE,
                    choices=[DATE_SOURCE_SITE, DATE_SOURCE_MANUAL],
                    help="site=现读 KPLC 官网公告（默认）；manual=用 --date")
    ap.add_argument("--date", default=f"{DEFAULT_YEAR:04d}-{DEFAULT_MONTH:02d}-{DEFAULT_DAY:02d}",
                    help="仅 --date-source manual 时生效")
    ap.add_argument("--hour", type=int, default=TRIGGER_HOUR)
    ap.add_argument("--minute", type=int, default=TRIGGER_MIN)
    args = ap.parse_args()

    want = args.mode or args.mode_pos or "real"
    y, m, d = (int(x) for x in args.date.split("-"))
    try:
        out = run(emit=_cli_emit, mode=want, off_sec=args.off_sec,
                  wait_sec=args.wait_sec, date_source=args.date_source,
                  year=y, month=m, day=d,
                  hour=args.hour, minute=args.minute)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
