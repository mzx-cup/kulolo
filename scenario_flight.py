r"""航班出行卡片：在桌面智慧建议里唤起「FM9101 → 办理值机」那张航班卡。

两条路，一主一备
----------------
**主路（mock 直投，成功率接近 100%）**：把一条 ``MockIntentEvent`` 直投给
``com.transsion.atomicbrain/.debug.DebugService``，TACS 按 ``serviceId=65376``
从 APK 预置目录加载 TPK ``com.transsion.atomicbrain.aitips.flightreminder``
（``loadTPK: dir=.../files/tpk/65376``）并渲染成卡。这条路不碰短信、不碰
``SmsDataPercept``、不碰规则引擎，也不受 ``persist.sys.fans.support`` 影响。

**备路（真实短信链路，只有在 fans 版 ROM 上才可能成功）**：用 sms-mock 技能
往收件箱写一条航班短信 → 感知器抽出 ``scene=flight`` → ``FlightManager``
接管，按起飞前 24h / 6h 这一刻决策出卡。用户口径的操作序列是：

    起飞前 24 小时（或 6 小时）的前一分钟 → 息屏等 1 分钟 → 亮屏上滑解锁 → 出卡

为什么真实链路在多数机器上永远不出卡（代码级根因，别再重复踩）
------------------------------------------------------------
``Lcom/transsion/atomicbrain/rule/engine/flight/FlightManager;.isEnabled()Z``
的字节码（full 包 classes6.dex ``code_off=106648``）是：

    IS_FANS_ROM = "1".equals(SystemProperties.get("persist.sys.fans.support", "0"))
    isEnabled() = IS_FANS_ROM && !RuleManager.shouldSkipByIntentList(
                       "transsion.intent.aitips.AITIPS_Flight_Reminder")

而所有入口（``onSmsExtract`` / ``onChange`` / ``onRefund``）都是这个形状::

    [5]  invoke FlightManager.isEnabled
    [9]  if-eqz -> 14          # 不满足就直接 return-void
    [11] invoke data/flight/FlightManager.onSmsExtract
    [14] return-void

**不是 fans ROM 就静默返回，一行日志都不打。** 这就是「短信提取成功、
``onBusEvent`` 也打了、然后什么都没有」的真正原因 —— 卡在
``persist.sys.fans.support != 1``，不是云端配置、不是短信正文、不是时间点。

``setprop persist.sys.fans.support 1`` 需要 root（SELinux + property_contexts
限制），普通 user 版固件改不了，所以本模块的策略是：

1. 先读一次 ``persist.sys.fans.support``，是 ``1`` 才认真跑备路；
2. 否则直接说明原因、跳过备路，主路直投兜底（主路不看这个属性）。

装 full 包只解决「有没有 DebugService」这一个问题，不解决 fans 属性门槛
（两条是独立的）。不过 17.00.00.119 起的 release 包已经把
``.debug.DebugService`` 裁掉了，此时直投改走 DemoHost（``com.example.tpk.client``）
的 ``.RuleMockService``，缺包会自动从共享盘装 —— 不用再为了直投去装 full 包。

主路调用方式（真机 2026-11-20 中/英/阿三种语言各出卡一次；组件由
``card_inject.resolve_channel`` 运行时挑，下面写的是老固件那条通道）
----------------------------------------------------------------------
::

    am start-service --user 0 -n <resolve_channel 返回的组件> \
      -a <resolve_channel 返回的 action> \
      --es action_type mock_json --es data_type MOCK_INTENT \
      --es request_id <任意> --es json_data <BASE64> --ez json_b64 true

渲染字段（TPK 65376 的 ``pages/index.json`` 里 ``@data/*``）::

    tvFlightNo       大字航班号            FM9101
    tvFromCityName   出发城市              上海虹桥
    tvFromTerminal   出发航站楼            T2
    tvToCityName     到达城市              北京大兴
    tvToTerminal     到达航站楼            （空）
    tvDepartsTime    起飞时间              18:15
    tvArrivesTime    到达时间              20:30
    tvCheckIn        右侧状态              办理值机
    tvSeparator      箭头                  →
    checkInVisibility / separatorVisibility   都填 visible

四个必踩的坑（与快递卡/停电卡同一套，见 :mod:`card_inject`）：只能
``am start-service``、载荷必须 base64、``json_b64`` 是布尔用 ``--ez``、
渲染字段必须放在 ``businessData.data`` 里。

卡片本体（1208x2644 真机 dump）落在 ``(639,238)-(1125,724)``，486x486，
即屏宽 53%~93%、屏高 9%~27%；``mPriority=590000`` 排在轮播第 2 位，
回桌面后要在智慧建议小部件里**竖滑** 2~4 次才露出来。
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import time

import card_inject
from phone_ctl import (
    KEY_HOME,
    KEY_WAKEUP,
    Device,
    UiError,
)

from scenario_birthday import (
    Runner,
    _cli_emit,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)

# ── 卡片标识 ────────────────────────────────────────────────────────
FLIGHT_INTENT_ID = "transsion.intent.aitips.AITIPS_Flight_Reminder"
FLIGHT_SERVICE_ID = "65376"

# 默认航班（与截图里的那张一致）
DEFAULT_FLIGHT_NO = "FM9101"
DEFAULT_FROM_CITY = "上海虹桥"
DEFAULT_FROM_TERMINAL = "T2"
DEFAULT_TO_CITY = "北京大兴"
DEFAULT_TO_TERMINAL = ""
DEFAULT_DEPART_HOUR = 18
DEFAULT_DEPART_MINUTE = 15
DEFAULT_ARRIVE_HOUR = 20
DEFAULT_ARRIVE_MINUTE = 30

# 用户口径：起飞前 24 / 6 小时的那一刻，提前一分钟息屏
LEAD_HOURS = 24
OFF_SECONDS = 70          # 息屏跨过那个整点；用户说「等 1 分钟」
SMS_WATCH_SEC = 12        # 解锁后先盯多久，看真实链路出没出卡
MOCK_WATCH_SEC = 25       # 直投后盯多久（轮播要滑几次）

# 短信（备路）用的发件号与正文模板
DEFAULT_SENDER = "95530"
DEFAULT_BODY_ZH = ("【中国东方航空】尊敬的旅客，您好！您预订的 {flight_no} 航班"
                   "（{from_city}{from_terminal}-{to_city}{to_terminal}）将于"
                   "{date_cn} {depart_time} 起飞，请提前2小时到达机场办理值机。")

# ── 三语文案 ────────────────────────────────────────────────────────
#
# 键名照抄 TPK 65376 的 `pages/index.json` 里的 `@data/*`。阿语是 RTL，
# 箭头会渲染成反向的「←」、文字整体靠右（真机实测）。
CARD_TEXTS: dict[str, dict[str, str]] = {
    "zh": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvFromCityName": DEFAULT_FROM_CITY,
        "tvFromTerminal": DEFAULT_FROM_TERMINAL,
        "tvToCityName": DEFAULT_TO_CITY,
        "tvToTerminal": DEFAULT_TO_TERMINAL,
        "tvDepartsTime": "18:15",
        "tvArrivesTime": "20:30",
        "tvCheckIn": "办理值机",
        "tvSeparator": "→",
        "checkInVisibility": "visible",
        "separatorVisibility": "visible",
    },
    "en": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvFromCityName": "Shanghai Hongqiao",
        "tvFromTerminal": DEFAULT_FROM_TERMINAL,
        "tvToCityName": "Beijing Daxing",
        "tvToTerminal": DEFAULT_TO_TERMINAL,
        "tvDepartsTime": "18:15",
        "tvArrivesTime": "20:30",
        "tvCheckIn": "Check in",
        "tvSeparator": "→",
        "checkInVisibility": "visible",
        "separatorVisibility": "visible",
    },
    "ar": {
        "tvFlightNo": DEFAULT_FLIGHT_NO,
        "tvFromCityName": "شنغهاي هونغتشياو",
        "tvFromTerminal": DEFAULT_FROM_TERMINAL,
        "tvToCityName": "بكين العاصمة",
        "tvToTerminal": DEFAULT_TO_TERMINAL,
        "tvDepartsTime": "18:15",
        "tvArrivesTime": "20:30",
        "tvCheckIn": "تسجيل الوصول",
        "tvSeparator": "→",
        "checkInVisibility": "visible",
        "separatorVisibility": "visible",
    },
}

# 桌面识别用关键词（中/英/阿）。main.py 的场景注册表直接引用这个常量，
# 保证「场景引擎自动识别」和「本模块重试前先看一眼」认的是同一批词。
CARD_KEYWORDS = (
    "航班出行提醒", "办理值机", "航班",
    "Flight Reminder", "Check in", "Check-in", "Flight",
    "تسجيل الوصول", "رحلة", "الرحلة",
    DEFAULT_FLIGHT_NO,
)

# ── 「延误」变体（同一张 TPK 的另一套 page） ────────────────────────
#
# 不是新卡，也不用新 intentId：``flightreminder.tpk`` 里有两套 page，
#   pages/index.json              delayVisibility=gone      ← 正常
#   pages/index_depart_delay.json delayVisibility=visible   ← 起飞时间右边挂黄方块
# 切换方式是在载荷**顶层**的 ``cardData.pageId`` 里写页面名（见
# :func:`card_inject.build_payload`）。出处是 brain 里
# ``TrainChinaCardPublisher.getCardData`` 的字节码：它 ``JSONObject.put("pageId", ...)``
# 放进 cardData，宿主再按这个名字去 TPK 里取页面。
#
# TPK 自带 i18n 只有 ``flight_delayed``（zh「延误」/ en「Delayed」），
# 没有阿语文件，所以阿语这条我们自己填。
DELAY_LABEL = {"zh": "延误", "en": "Delayed", "ar": "مؤجل"}

# 黄方块的样式（三个语言通用，取自 index_depart_delay.json 的 data 块）
DELAY_STYLE_VISIBLE = {
    "delayVisibility": "visible",
    "delay_bg_color": "#33FF5F0F",
    "delay_text_color": "#FF5F0F",
    "delay_22_image": "@tpk/assets/images/delay_22.png",
}
# 正常页里这三项都是「不显示」，显式传一遍免得残留上一张卡的样式
DELAY_STYLE_GONE = {
    "delayVisibility": "gone",
    "delay_bg_color": "#00000000",
    "delay_text_color": "#00000000",
    "delay_22_image": "",
}

# fans 版 ROM 的属性（真实链路的总开关）
FANS_PROP = "persist.sys.fans.support"

# sms-mock 技能的发送脚本（用户要求「让那个 skills 给手机发短信」）
SKILL_SEND_SMS = r"D:\Users\admin\.dsh\skills\sms-mock\scripts\send-sms.ps1"


def card_texts(lang: str, delay: bool = False) -> dict[str, str]:
    """取该语言的渲染字段，认不出的语言按英文出。

    ``delay=True`` 时切到「延误」形态：填 ``flightDelayedLabel``（黄方块里的
    字）并让 ``delayVisibility=visible``；同时把「办理值机」那一路的状态字
    关掉（``checkInVisibility=gone``），因为延误页本来就不显示值机提示。
    """
    out = dict(CARD_TEXTS.get(lang, CARD_TEXTS["en"]))
    if delay:
        out["flightDelayedLabel"] = DELAY_LABEL.get(lang, DELAY_LABEL["en"])
        out.update(DELAY_STYLE_VISIBLE)
        out["checkInVisibility"] = "gone"
        out["separatorVisibility"] = "gone"
    else:
        out.update(DELAY_STYLE_GONE)
    return out


def _run(dev: Device, cmd: str) -> str:
    """跑一条 shell 命令，输出压成一行（判定用，不抛异常）。"""
    try:
        return (dev.shell(cmd) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


# ── fans 属性探测 ───────────────────────────────────────────────────

def fans_prop(dev: Device) -> str:
    """读 ``persist.sys.fans.support``（读不到返回空串）。"""
    return _run(dev, f"getprop {FANS_PROP}").strip()


def is_fans_rom(dev: Device) -> bool:
    """这台机器是不是 fans 版 ROM（真实短信链路的第一道门槛）。"""
    return fans_prop(dev) == "1"


# ── 时间计算 ────────────────────────────────────────────────────────

def _depart_at(day: dt.date, hour: int, minute: int) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, int(hour), int(minute))


def _lead_point(depart: dt.datetime, lead_hours: int) -> dt.datetime:
    """起飞前 lead_hours 小时那一刻（用户口径要在这之前 1 分钟息屏）。"""
    return depart - dt.timedelta(hours=int(lead_hours))


def _sms_body(flight_no: str, from_city: str, from_terminal: str,
              to_city: str, to_terminal: str, depart: dt.datetime) -> str:
    """拼一条能被 ``struct_flight_*`` 规则抽全字段的航班短信。

    实测能命中 5 条规则（含 ``struct_flight_cn_airline``），抽得出
    flightNo / departure / arrival / departTime 四个字段。
    """
    return DEFAULT_BODY_ZH.format(
        flight_no=flight_no, from_city=from_city,
        from_terminal=from_terminal, to_city=to_city,
        to_terminal=to_terminal,
        date_cn=f"{depart.year}年{depart.month}月{depart.day}日",
        depart_time=f"{depart.hour:02d}:{depart.minute:02d}")


# ── 备路：让 sms-mock 技能发短信 ─────────────────────────────────────

def send_sms_via_skill(dev: Device, r: Runner, *, body: str,
                       sender: str = DEFAULT_SENDER) -> str:
    """调 sms-mock 技能的 ``send-sms.ps1`` 写一条短信，返回它的输出。

    为什么绕这一层：用户明确要求「让那个 skills 给手机发短信」。技能脚本做
    的事和直接 ``content insert`` 等价（``restricted:i:0`` + appops allow +
    落库校验），但它还额外做了「值里冒号转义、写完按 address 回查」两件事，
    串起来更省心。

    两个已知限制，这里已经处理：
    1. 技能的 ``Ensure-AdbRoot`` 在 user 版固件上会 throw —— 必须带
       ``-SkipRoot``，并事先把 ``appops WRITE_SMS`` 设为 allow。
    2. PowerShell 执行策略会拦 ``.ps1`` —— 必须
       ``powershell.exe -NoProfile -ExecutionPolicy Bypass -File``。

    脚本不存在或调用失败时抛 :class:`UiError`，由调用方决定是否退回
    ``scenario_courier.insert_sms`` 的原生写法。
    """
    if not os.path.isfile(SKILL_SEND_SMS):
        raise UiError(
            f"sms-mock 技能脚本不在 {SKILL_SEND_SMS}。"
            "请确认 DSH 用户级 skills 目录（$DSH_HOME/skills/sms-mock）已安装。")

    cmd = [
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", SKILL_SEND_SMS,
        "-Body", body,
        "-Sender", sender,
        "-Serial", str(dev.serial),
        "-SkipRoot",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as exc:  # noqa: BLE001
        raise UiError(f"调用 sms-mock 技能失败：{type(exc).__name__}: {exc}") from exc

    out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if "inserted" not in out:
        raise UiError(
            "sms-mock 技能没把短信写进去："
            f"rc={proc.returncode} out={out[:300]!r} err={err[:300]!r}。"
            "常见原因：①shell 的 appops WRITE_SMS 不是 allow（静默失败）；"
            "②正文里有单引号（脚本会直接拒绝）。")
    return out


def ensure_write_sms(dev: Device, r: Runner) -> None:
    """把 shell 的 ``appops WRITE_SMS`` 设成 allow（插库的总开关）。

    权限表里 ``WRITE_SMS: granted=true`` 不代表能用 —— appops 默认 reject，
    此时 ``content insert`` 返回 0、没有任何输出，但一行都不落库。
    """
    before = _run(dev, "appops get com.android.shell WRITE_SMS")
    _run(dev, "appops set com.android.shell WRITE_SMS allow")
    after = _run(dev, "appops get com.android.shell WRITE_SMS")
    if "allow" not in after:
        raise UiError(
            "无法把 com.android.shell 的 WRITE_SMS 设为 allow"
            f"（当前 {after or before or '读不到'}）；插短信会静默失败。")
    if "allow" in before:
        r.ok("WRITE_SMS 已是 allow")
    else:
        r.ok("WRITE_SMS 已设为 allow")
        r.log("说明：默认是 reject，此时 content insert 返回 0 但不落库")


def clear_inbox(dev: Device, r: Runner) -> None:
    """清空收件箱 —— 出行卡要求「收件箱里只有这一条短信」（用户 m03268）。"""
    out = _run(dev, "content delete --uri content://sms --where '_id>=1'")
    left = _run(dev, "content query --uri content://sms --projection _id")
    if "No result found" in left or not left:
        r.ok("收件箱已清空" + (f"（{out}）" if out else ""))
    else:
        r.log(f"警告：清空后还能查到短信：{left[:200]}")


# ── 主路：mock 直投 ────────────────────────────────────────────────

# 延误卡的识别关键词：除了航班卡通用词，还要认「延误」小方块
DELAY_KEYWORDS = CARD_KEYWORDS + ("延误", "Delayed", "مؤجل")

# 「延误」形态用的 TPK 页面（见文件上方「延误变体」注释）
DELAY_PAGE_ID = card_inject.PAGE_FLIGHT_DELAY


def inject_card(dev: Device, r: Runner, data: dict,
                page_id: str | None = None) -> str:
    """把航班卡直投进 TACS（通道由 card_inject.resolve_channel 挑）。"""
    return card_inject.inject(dev, r, FLIGHT_INTENT_ID, data, tag="flight",
                              page_id=page_id)


def _run_mock(dev: Device, r: Runner, *, lang: str,
              wait_sec: int = MOCK_WATCH_SEC,
              delay: bool = False) -> dict:
    """主路：清缓存 → 投卡 → 竖向滑轮播找卡。

    ``delay=True`` 走「延误」形态：投 ``pages/index_depart_delay.json``，
    卡片起飞时间右边会挂一个橙黄色「延误」小方块。
    """
    texts = card_texts(lang, delay=delay)
    page_id = DELAY_PAGE_ID if delay else None
    shown_title = "航班延误卡片" if delay else "航班出行卡片"
    keywords = DELAY_KEYWORDS if delay else CARD_KEYWORDS

    r.step(f"清掉原子化缓存（当前语言 {lang}）")
    card_inject.clear_atomic(dev, r)

    note = "，页 index_depart_delay.json" if delay else ""
    r.step(f"直投{shown_title}（MockIntentEvent → TACS / TPK 65376{note}）")
    out = inject_card(dev, r, texts, page_id=page_id)
    if not card_inject.dispatch_ok(out):
        raise UiError(card_inject.dispatch_error(out))
    r.ok("intent 已被 TACS 接住")

    found, kw, box = card_inject.wait_card(
        dev, r, FLIGHT_INTENT_ID, keywords,
        wait_sec=int(wait_sec), shot_tag=shown_title)
    # box 为 None 说明卡只在日志里被证明下发了，桌面上并没有滑出来 ——
    # 主路要求「桌面上真的看到」，否则算失败（否则会把没出卡报成成功）。
    if found is None or box is None:
        detail = (f"（日志旁证：{found}）" if found else "")
        raise UiError(
            "直投的 intent 被接住了，但桌面上没滑出卡片。"
            f"{detail}"
            "常见原因：①小部件被别的高优先级卡占满（先 pm clear launcher3 + "
            "atomicbrain 再来）；②当前语言不在中/英/阿三语里，文案对不上。")
    return {"card_texts": (found,), "card_keyword": kw or "", "card_box": box,
            "lang": lang, "path": "mock", "dispatch": out,
            "page_id": page_id or "", "delay": delay}


def _run_real(dev: Device, r: Runner, *, lang: str, target_day: dt.date,
              depart_hour: int, depart_minute: int, lead_hours: int,
              flight_no: str, from_city: str, from_terminal: str,
              to_city: str, to_terminal: str, sender: str, body: str | None,
              off_sec: int, wait_sec: int) -> dict:
    """备路：用户口径 —— 起飞前 N 小时前 1 分钟息屏 → 跨点 → 亮屏解锁 → 出卡。"""
    depart = _depart_at(target_day, depart_hour, depart_minute)
    point = _lead_point(depart, lead_hours)
    start = point - dt.timedelta(minutes=1)

    r.step(f"清空收件箱（出行卡要求只有一条短信）")
    clear_inbox(dev, r)

    r.step(f"把系统时间调到 {start:%Y-%m-%d %H:%M}（起飞前 {lead_hours}h 的前一分钟）")
    set_system_datetime(dev, r, start.date(), start.hour, start.minute)
    r.ok(f"设备时间 {_run(dev, 'date \"+%Y-%m-%d %H:%M:%S %Z\"')}")

    ensure_write_sms(dev, r)
    text = body or _sms_body(flight_no, from_city, from_terminal,
                             to_city, to_terminal, depart)
    r.step(f"用 sms-mock 技能写航班短信（{sender}）")

    # 关掉旧日志，让「感知器有没有认领」的证据干净
    _run(dev, "logcat -c")
    used_skill = True
    try:
        out = send_sms_via_skill(dev, r, body=text, sender=sender)
        r.ok(f"sms-mock 技能：{out}")
    except UiError as exc:
        used_skill = False
        r.log(f"sms-mock 技能不可用，改走原生 content insert：{exc}")
        import scenario_courier
        scenario_courier.insert_sms(dev, r, sender=sender, body=text,
                                    when=start, restricted=True)
        r.ok("已用 content insert 写入（restricted=0）")

    # 真实收到短信时系统会发 SMS_RECEIVED；content insert 本身不会触发这个
    # 广播。补发同一个系统事件，避免本机没有 sms-mock skill 时只落库、不进
    # FlightManager.onSmsExtract。
    _run(dev, "am broadcast -a android.provider.Telephony.SMS_RECEIVED")

    r.step(f"息屏 {off_sec} 秒，跨过起飞前 {lead_hours} 小时那一刻")
    dev.key(KEY_HOME)
    time.sleep(0.5)
    dev.stayon(False)
    time.sleep(0.3)
    dev.key(223)                       # KEYCODE_SLEEP
    if not _wait_screen_on(dev, False, timeout=1.5):
        r.log("警告：息屏后屏幕仍是亮的")
    for remain in range(int(off_sec), 0, -1):
        r.check()
        if remain % 5 == 0 or remain == 1:
            r.tick(remain)
        time.sleep(1)
    r.ok(f"设备时间 {_run(dev, 'date \"+%H:%M:%S\"')}")

    r.step("亮屏并上滑解锁")
    dev.key(KEY_WAKEUP)
    if not _wait_screen_on(dev, True, timeout=3.0):
        r.log("警告：亮屏超时")
    dev.stayon(True)
    time.sleep(2.5)                    # AOD → 锁屏动画，早滑会被吞
    _unlock_with_retries(dev, r, unlock_retries=3)
    dev.stayon(True)
    time.sleep(0.8)
    ensure_home_before_confirm(dev, r)
    r.ok("已解锁到桌面")

    r.step(f"等真实链路出卡（{SMS_WATCH_SEC} 秒）")
    found, kw, box = card_inject.wait_card(
        dev, r, FLIGHT_INTENT_ID, CARD_KEYWORDS,
        wait_sec=int(max(6, min(SMS_WATCH_SEC, wait_sec))), shot_tag=None)
    # 注意：wait_card 在「桌面没看到卡、但日志证明已下发」时会返回一句固定文案
    # （见 card_inject.wait_card 的兜底分支），那不是真的在桌面上看到了卡。
    # 真实链路出卡必须以「控件树命中」为准，否则会把「没出卡」误报成成功。
    on_screen = found is not None and box is not None
    if on_screen:
        r.ok(f"命中「{found}」")
        r.shot("航班出行卡片")
    elif found is not None:
        r.log(f"日志显示卡已下发到轮播，但桌面上没滑出来：{found}")
    else:
        r.log("真实链路没在窗口内出卡 —— 若这台不是 fans 版 ROM，这是预期结果"
              "（FlightManager.isEnabled() 直接静默返回）")
    return {"card_texts": (found,) if on_screen else (),
            "card_keyword": (kw or "") if on_screen else "",
            "card_box": box, "lang": lang,
            "path": "sms" if on_screen else "none",
            "sms_body": text, "used_skill": used_skill,
            "lead_point": point.strftime("%Y-%m-%d %H:%M"),
            "sms_at": start.strftime("%Y-%m-%d %H:%M")}


# ── 主入口 ─────────────────────────────────────────────────────────

def run(dev: Device | None = None, emit=None, *,
        mode: str = "sms",
        variant: str = "normal",
        flight_no: str = DEFAULT_FLIGHT_NO,
        from_city: str = DEFAULT_FROM_CITY,
        from_terminal: str = DEFAULT_FROM_TERMINAL,
        to_city: str = DEFAULT_TO_CITY,
        to_terminal: str = DEFAULT_TO_TERMINAL,
        depart_hour: int = DEFAULT_DEPART_HOUR,
        depart_minute: int = DEFAULT_DEPART_MINUTE,
        arrive_hour: int = DEFAULT_ARRIVE_HOUR,
        arrive_minute: int = DEFAULT_ARRIVE_MINUTE,
        lead_hours: int = LEAD_HOURS,
        off_sec: int = OFF_SECONDS,
        wait_sec: int = MOCK_WATCH_SEC,
        sender: str = DEFAULT_SENDER,
        body: str | None = None,
        day_offset: int = 0,
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    """跑完整场景。

    ``variant``：
      - ``normal``（默认）：普通航班出行卡（TPK 65376 的 ``pages/index.json``），
        右侧状态显示「办理值机」。
      - ``delay``：**延误变体**（``pages/index_depart_delay.json``），起飞时间
        右边挂橙黄色「延误」小方块。同一张 TPK、同一个 intentId，只切页面。

    ``mode``：
      - ``sms``（默认）：只按用户口径跑真实短信链路（起飞前 24h 前 1 分钟 →
        息屏 1 分钟 → 亮屏解锁），解锁后盯 12 秒；真实短信未出卡时直接报错，
        绝不改走直投。
      - ``mock``：跳过短信与息屏，改完时间直接投卡（几秒出卡，调试用）。
      - ``auto``：真实短信未出卡时允许回退直投。

    **延误变体没有真实短信链路**：``FlightManager`` 的延误分支同样在
    ``isEnabled()`` 里被 fans 属性挡着，所以 ``variant="delay"`` 一律走直投。
    """
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    delay = (variant or "normal").strip().lower() in ("delay", "delayed", "延误")
    if delay and (mode or "auto").strip().lower() != "mock":
        mode = "mock"
    mode = (mode or "auto").strip().lower()
    if mode not in ("auto", "mock", "sms"):
        mode = "auto"
    lead_hours = max(1, min(72, int(lead_hours)))
    off_sec = max(10, min(300, int(off_sec)))
    wait_sec = max(5, min(180, int(wait_sec)))

    lang = card_inject.device_lang(dev)
    fans = fans_prop(dev)
    target_day = device_date(dev) + dt.timedelta(days=int(day_offset or 0))
    depart = _depart_at(target_day, depart_hour, depart_minute)

    result = {
        "mode": mode, "variant": "delay" if delay else "normal",
        "lang": lang, "fans_prop": fans,
        "flight_no": flight_no, "lead_hours": lead_hours,
        "depart_at": depart.strftime("%Y-%m-%d %H:%M"),
        "off_sec": off_sec, "wait_sec": wait_sec,
    }
    r.log(f"系统语言 {lang}；{FANS_PROP}={fans or '（空）'}")
    r.log(f"卡片文案：{flight_no} / {from_city}{from_terminal} → "
          f"{to_city}{to_terminal} / {depart_hour:02d}:{depart_minute:02d}"
          + ("（延误变体）" if delay else ""))
    if delay:
        r.log("延误变体只走直投：FlightManager 的延误分支同样被 "
              "IS_FANS_ROM 挡着，真实短信链路过不去")

    if mode != "mock" and not is_fans_rom(dev):
        if mode == "sms":
            r.log(
                "这台机器不是 fans 版 ROM（persist.sys.fans.support != 1），"
                "短信链路会被 FlightManager.isEnabled() 拦截；本档只报失败，不回退直投。")
        else:
            r.log(
                "这台机器不是 fans 版 ROM（persist.sys.fans.support != 1）。"
                "航班卡真实短信链路会被 FlightManager.isEnabled() 拦截，"
                "本轮允许按 auto 策略回退直投。")

    mock = None
    real = None

    # ── 主路：直投 ─────────────────────────────────────────────
    if mode == "mock":
        mock = _run_mock(dev, r, lang=lang, wait_sec=wait_sec, delay=delay)
    else:
        # ── 备路：真实短信链路 ────────────────────────────────────
        try:
            real = _run_real(
                dev, r, lang=lang, target_day=target_day,
                depart_hour=int(depart_hour), depart_minute=int(depart_minute),
                lead_hours=lead_hours, flight_no=flight_no,
                from_city=from_city, from_terminal=from_terminal,
                to_city=to_city, to_terminal=to_terminal,
                sender=sender, body=body, off_sec=off_sec, wait_sec=wait_sec)
            result.update({k: v for k, v in real.items() if k != "card_texts"})
        except UiError as exc:
            r.log(f"真实链路中断：{exc}")
            if mode == "sms":
                raise

        if real and real.get("card_texts"):
            result["path"] = "sms"
            result["lang"] = real.get("lang", lang)
            if real.get("card_box"):
                result["card_box"] = real["card_box"]
            if real.get("card_keyword"):
                result["card_keyword"] = real["card_keyword"]
        else:
            if mode == "sms":
                raise UiError(
                    "真实航班短信已写入并完成时间窗口，但桌面未出现航班卡；"
                    "sms 模式不会再自动改走 mock。请检查 FlightManager 日志、短信格式或规则频控。")
            r.step("真实链路没出卡，改走直投主路（MockIntentEvent → TACS）")
            mock = _run_mock(dev, r, lang=lang,
                             wait_sec=max(wait_sec, MOCK_WATCH_SEC),
                             delay=delay)

    if mock is not None:
        result["path"] = mock.get("path", "mock")
        result["lang"] = mock.get("lang", lang)
        if mock.get("card_box"):
            result["card_box"] = mock["card_box"]
        if mock.get("card_keyword"):
            result["card_keyword"] = mock["card_keyword"]
        if mock.get("page_id"):
            result["page_id"] = mock["page_id"]

    shown_title = "航班延误卡片" if delay else "航班出行卡片"
    r.step(f"确认{shown_title}")
    shown = ""
    if mock and mock.get("card_texts"):
        shown = mock["card_texts"][0]
        r.ok(f"直投已出卡：{shown}（不再重扫，重扫会把轮播划走）")
    elif real and real.get("card_texts"):
        shown = real["card_texts"][0]
        r.ok(f"真实链路已出卡：{shown}（不再重扫）")
    else:
        ensure_home_before_confirm(dev, r)
        ok = r.confirm()
        if not ok:
            raise UiError(
                f"两条路都没在窗口内看到{shown_title}。"
                "①直投没被接住时看上面 inject 的返回值：新固件的 atomicbrain"
                " 裁掉了 .debug.DebugService，直投改走 DemoHost（com.example.tpk.client）"
                " 的 .RuleMockService，缺包会自动从共享盘装；"
                "②真实链路还需要 fans 版 ROM（persist.sys.fans.support=1）。")
        shown = r.card_hint or "（自动识别确认）"

    dev.stayon(False)
    result["device_time_after"] = _run(dev, "date \"+%Y-%m-%d %H:%M:%S %Z\"")
    result["steps"] = r._no
    result["ok"] = True
    how = {"sms": "真实短信链路触发", "mock": "mock 直投触发",
           "none": "未认出"}.get(result.get("path") or "", "未知")
    result["summary"] = (
        f"完成。航班 {flight_no}（{depart_hour:02d}:{depart_minute:02d} 起飞），"
        f"出卡方式：{how}，形态：{'延误' if delay else '正常'}，"
        f"语言 {result.get('lang')}，"
        f"桌面智慧建议{'出现' if shown else '未确认'}{shown_title}。")
    return result


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="航班出行卡片（mock 直投 / 真实短信链路）")
    ap.add_argument("mode_pos", nargs="?", default="", help="（兼容旧用法）auto/mock/sms")
    ap.add_argument("--mode", default="", choices=["", "auto", "mock", "sms"])
    ap.add_argument("--variant", default="normal", choices=["normal", "delay"],
                    help="normal=普通航班卡；delay=延误变体（黄方块「延误」）")
    ap.add_argument("--flight-no", default=DEFAULT_FLIGHT_NO)
    ap.add_argument("--depart-hour", type=int, default=DEFAULT_DEPART_HOUR)
    ap.add_argument("--depart-minute", type=int, default=DEFAULT_DEPART_MINUTE)
    ap.add_argument("--lead-hours", type=int, default=LEAD_HOURS)
    ap.add_argument("--off-sec", type=int, default=OFF_SECONDS)
    ap.add_argument("--wait-sec", type=int, default=MOCK_WATCH_SEC)
    ap.add_argument("--sender", default=DEFAULT_SENDER)
    ap.add_argument("--day-offset", type=int, default=0)
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填 —— Device() 默认按字母序取第一台，"
                         "很可能挑到没装 full 包的那台，直投会报 no service started")
    ns = ap.parse_args()

    want = ns.mode or ns.mode_pos or "auto"
    dev = None
    if ns.serial:
        from phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    try:
        out = run(dev=dev, emit=_cli_emit, mode=want, variant=ns.variant,
                  flight_no=ns.flight_no,
                  depart_hour=ns.depart_hour, depart_minute=ns.depart_minute,
                  lead_hours=ns.lead_hours, off_sec=ns.off_sec,
                  wait_sec=ns.wait_sec, sender=ns.sender,
                  day_offset=ns.day_offset)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
