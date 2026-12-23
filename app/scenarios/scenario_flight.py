"""航班值机提醒：短信入库 → 原子化感知 → 航班业务规则 → 桌面卡片。

默认 sms：正式环境查询真实航班；设备已在测试环境时可模拟业务状态并在结束后恢复。
优先通过本机 sms-mock skill 的 UTF-8 BodyFile 写入；没有 skill 时
可使用 SmsMock 同源内置写入。选择 skill 后执行失败不会再重复写入。
保留收件箱、原行程、服务进程和频控；只按明确的同日业务窗口调时，
失败不清缓存、不换日、不回退卡片直投。旧 auto 参数兼容为 sms。

沿用设备当前云环境。国内出行管线 persist.sys.fans.support 在 root 机上由
trip_environment.ensure_fans_pipeline() 自动 setprop 打开（不要求出厂 FANS 版）。
默认在起飞前6小时的前一分钟写短信，息屏跨过节点后解锁、检查值机卡。
24小时前窗口需明确填写起飞日期，使触发窗口仍在手机当前测试日。

mock 仅供明确选择的卡面调试，绕过短信和业务规则，不用于频控验收；
正式环境使用航班已公布的延误，测试环境可模拟延误状态及预计时间。
"""
from __future__ import annotations

import datetime as dt
import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
from app.devices.sms_mock import insert_sms, insert_for_perception, require_root
from app.devices.phone_ctl import (
    KEY_HOME,
    KEY_WAKEUP,
    Device,
    UiError,
)

from app.scenarios.scenario_birthday import (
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
LEAD_HOURS = 6
OFF_SECONDS = 70          # 息屏跨过那个整点；用户说「等 1 分钟」
SMS_WATCH_SEC = 12        # 解锁后先盯多久，看真实链路出没出卡
MOCK_WATCH_SEC = 25       # 直投后盯多久（轮播要滑几次）

# 短信（备路）用的发件号与正文模板
DEFAULT_SENDER = "95530"
DEFAULT_BODY_ZH = ("【中国东方航空】航班{flight_no}，{date_cn} {depart_time}，"
                   "{from_city}{from_terminal}-{to_city}{to_terminal}；"
                   "计划起飞时间{date_cn} {depart_time}。"
                   "请提前2小时到达机场办理值机。")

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
# 没有阿语文件，所以阿语这条我们自己填（**仅 mock 直投有效**）。
# 真实链路（_run_real）阿语系统同样回退英文，命中靠 flight_no + "delayed"/"check in"，
# 见 _run_real 里 words 的注释。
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

# 国内出行管线的属性（真实链路的总开关；root 机由 ensure_fans_pipeline 自动置 1）
FANS_PROP = "persist.sys.fans.support"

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
    """这台机器当前是否已开国内管线（true = 属性为 1）。"""
    return fans_prop(dev) == "1"


# ── 时间计算 ────────────────────────────────────────────────────────

def _depart_at(day: dt.date, hour: int, minute: int) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, int(hour), int(minute))


def _sync_default_delay_day(dev: Device, r: Runner, travel_date: str, flight_source: str) -> None:
    """One-click delay search uses today's flights even if a prior card left a stale clock."""
    if travel_date or flight_source != "query" or fast_clock.read_auto_time(dev) != "0":
        return
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    phone_day = device_date(dev)
    if abs((phone_day - today).days) <= 1:
        return
    result = fast_clock.restore_auto_time(dev)
    if not result.get("ok") or device_date(dev) != today:
        raise UiError(f"手机日期为 {phone_day}，与当天 {today} 不一致；自动校时未成功，请先校正设备日期")
    r.log(f"手机原停在 {phone_day}，已恢复自动校时；按当天 {today} 搜索航班")


def _lead_point(depart: dt.datetime, lead_hours: int) -> dt.datetime:
    """起飞前 lead_hours 小时那一刻（用户口径要在这之前 1 分钟息屏）。"""
    return depart - dt.timedelta(hours=int(lead_hours))


def _sms_body(flight_no: str, from_city: str, from_terminal: str,
              to_city: str, to_terminal: str, depart: dt.datetime) -> str:
    """同时适配旧版「日期→航线」和 X6765 新版「航线→日期」提取规则。"""
    return DEFAULT_BODY_ZH.format(
        flight_no=flight_no, from_city=from_city,
        from_terminal=from_terminal, to_city=to_city,
        to_terminal=to_terminal,
        date_cn=f"{depart.year}年{depart.month}月{depart.day}日",
        depart_time=f"{depart.hour:02d}:{depart.minute:02d}")


def _sms_failure_hint(logs: str) -> str:
    """解释固件的业务拒绝，不把 QUERY 误报为短信失败或频控耗尽。"""
    if "bulk-import skipped dispatch" in logs:
        return "系统将短信当作批量导入并跳过感知事件，尚未进入航班规则；保留收件箱和频控，不回退直投。"
    if "Stale(source=QUERY)" in logs:
        return ("航班接口返回 dataUpdateSource=QUERY；本机固件只采纳 PUSH，"
                "缺少对应航班号、起飞日期的订阅推送数据。"
                "请检查当前云环境的订阅回调和数据；重复写短信不会解决此条件。")
    if "source=PUSH" in logs:
        return ("已收到 PUSH 航班数据。还需检查起飞前24/6小时窗口、"
                "首次入库时间、提醒开关、已有点击/关闭状态及渲染过滤；"
                "本机固件不会补发首次入库晚于起飞前6小时的值机提醒。")
    return "检查短信提取的航班号/日期、当前航班接口、业务窗口与设备频控。"


# ── 备路：让 sms-mock 技能发短信 ─────────────────────────────────────

def send_sms_via_skill(dev: Device, r: Runner, *, body: str,
                       sender: str = DEFAULT_SENDER) -> str:
    """兼容旧入口：统一经 UTF-8 BodyFile 调 skill，失败不回退。"""
    return insert_sms(dev, r, sender=sender, body=body, writer="skill")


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
              off_sec: int, wait_sec: int, sms_writer: str = "auto", delay: bool = False, delay_minutes: int = 60,
              probe_keywords=None, probe_words=None, probe_tag: str = "航班出行卡片",
              probe_step: str = "") -> dict:
    """备路：用户口径 —— 起飞前 N 小时前 1 分钟息屏 → 跨点 → 亮屏解锁 → 出卡。

    「短信 → 出卡」这一段是通用的，所以易安检（AITIPS_Airport_Security）这类
    同样由航班短信触发的附属卡也复用它。但盯卡的**关键词**必须由调用方给：
    默认按航班号 + 「值机 / 延误」认卡，对易安检这类卡面既没有航班号、
    也没有「值机」字样的卡会一直判「不是目标卡」，刷满观察窗口后误报失败。
    probe_keywords / probe_words 传 None 时保持原行为（航班值机 / 延误卡）。
    """
    depart = _depart_at(target_day, depart_hour, depart_minute)
    point = _lead_point(depart + dt.timedelta(minutes=delay_minutes if delay else 0), lead_hours)
    start = point - dt.timedelta(minutes=1)

    if start.date() != device_date(dev):
        raise UiError("短信频控验证不自动换日：触发窗口必须在手机当前测试日。"
                      "24小时前窗口请明确填写次日的起飞日期，或选择当天的6小时前窗口")
    r.log("保留收件箱、航班行程和频控，不清缓存、不回退直投")

    r.step(f"把系统时间调到 {start:%Y-%m-%d %H:%M}（起飞前 {lead_hours}h 的前一分钟）")
    set_system_datetime(dev, r, start.date(), start.hour, start.minute)
    r.ok(f"设备时间 {_run(dev, 'date \"+%Y-%m-%d %H:%M:%S %Z\"')}")

    ensure_write_sms(dev, r)
    text = body or _sms_body(flight_no, from_city, from_terminal,
                             to_city, to_terminal, depart)
    r.step(f"用 SmsMock / sms-mock skill 写航班短信（{sender}）")

    # 关掉旧日志，让「感知器有没有认领」的证据干净
    _run(dev, "logcat -c")
    insert_for_perception(dev, r, sender=sender, body=text, writer=sms_writer)
    r.ok("短信已写入，等待系统感知和业务规则处理")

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

    r.step(probe_step or f"等短信链路出卡（{max(60, wait_sec)} 秒，保留频控）")
    # 盯卡判据：调用方给了 probe_keywords 就用它，且以「关键词命中」为准；
    # 否则沿用航班号 + 「值机 / 延误」文案的旧判据。
    probe_kw = probe_keywords or (flight_no,)
    if probe_words is None:
        words = ("延误", "delayed", "مؤجل") if delay else ("值机", "check in", "check-in", "تسجيل")
        keyword_enough = bool(not delay and lead_hours == 24)
    else:
        words = tuple(probe_words)
        keyword_enough = True
    deadline = time.monotonic() + max(60, wait_sec)
    hit = None
    while time.monotonic() < deadline:
        r.check()
        candidate = card_probe.find_card_fast(dev, probe_kw, log=r.log)
        if candidate:
            texts = " / ".join(candidate.texts)
            if keyword_enough or any(word in texts.lower() for word in words):
                hit = candidate
                break
        time.sleep(1)
    found = " / ".join(hit.texts) if hit else None
    kw, box = (hit.keyword, hit.box) if hit else (None, None)
    if hit:
        r.pre_hit = hit
    # 注意：wait_card 在「桌面没看到卡、但日志证明已下发」时会返回一句固定文案
    # （见 card_inject.wait_card 的兜底分支），那不是真的在桌面上看到了卡。
    # 真实链路出卡必须以「控件树命中」为准，否则会把「没出卡」误报成成功。
    on_screen = found is not None and box is not None
    if on_screen:
        r.ok(f"命中「{found}」")
        r.shot(probe_tag)
    elif found is not None:
        r.log(f"日志显示卡已下发到轮播，但桌面上没滑出来：{found}")
    else:
        r.log("观察窗口内未识别到值机卡；保留现有行程和频控，检查 FlightService 日志")
    return {"card_texts": (found,) if on_screen else (),
            "card_keyword": (kw or "") if on_screen else "",
            "card_hit": hit if on_screen else None,
            "card_box": box, "lang": lang,
            "path": "sms" if on_screen else "none",
            "sms_body": text, "sms_writer": sms_writer,
            "lead_point": point.strftime("%Y-%m-%d %H:%M"),
            "sms_at": start.strftime("%Y-%m-%d %H:%M")}


# ── 主入口 ─────────────────────────────────────────────────────────

def run(dev: Device | None = None, emit=None, *,
        mode: str = "sms",
        variant: str = "normal",
        flight_no: str = "",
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
        day_offset: int = 0, travel_date: str = "", sms_writer: str = "auto",
        flight_source: str = "query", from_code: str = "SHA", to_code: str = "PKX",
        checkin_table: str = "C03-D07", delay_minutes: int = 60,
        dep_city: str = "", arr_city: str = "",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    """跑完整场景。

    ``variant``：
      - ``normal``（默认）：普通航班出行卡（TPK 65376 的 ``pages/index.json``），
        右侧状态显示「办理值机」。
      - ``delay``：**延误变体**（``pages/index_depart_delay.json``），起飞时间
        右边挂橙黄色「延误」小方块。同一张 TPK、同一个 intentId，只切页面。

    ``mode``：
      - ``sms``（默认）：短信写入后跨过起飞前6小时节点，息屏亮屏并检查桌面；
        不清收件箱、行程或频控，未出卡时直接报错，
        绝不改走直投。
      - ``mock``：跳过短信与息屏，改完时间直接投卡（几秒出卡，调试用）。
      - ``auto``：兼容旧参数，等同 sms，禁止回退直投。

    延误变体走同一短信管线，按预计起飞时间计算窗口，结束恢复服务端数据。
    """
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.preserve_frequency = True
    require_root(dev)
    delay = (variant or "normal").strip().lower() in ("delay", "delayed", "延误")
    mode = (mode or "sms").strip().lower()
    if mode == "auto":
        mode = "sms"  # 兼容旧配置，禁止自动回退。
    if mode not in ("mock", "sms"):
        raise UiError("航班触发方式只能是短信 sms 或明确选择的调试 mock")
    if delay and mode == "sms":
        _sync_default_delay_day(dev, r, travel_date, flight_source)
    starting_day = device_date(dev)
    if mode == "sms":
        if day_offset:
            raise UiError("短信频控验证禁止自动顺延日期")
        from app.domain.trip_environment import ensure_fans_pipeline, ensure_prod_cloud, require_device_network
        ensure_fans_pipeline(dev, r)
        ensure_prod_cloud(dev, r)
        require_device_network(dev, r, test_cloud=False)
    lead_hours = max(1, min(72, int(lead_hours)))
    off_sec = max(10, min(300, int(off_sec)))
    wait_sec = max(5, min(180, int(wait_sec)))

    lang = card_inject.device_lang(dev)
    fans = fans_prop(dev)
    if mode == "sms" and device_date(dev) != starting_day:
        raise UiError("准备过程中手机日期发生变化，停止触发；不自动换日，请确认手机测试日期后再运行")
    target_day = dt.date.fromisoformat(travel_date) if travel_date else starting_day
    if mode == "sms" and lead_hours == 24:
        # 24 小时窗口的触发点（起飞前 24h 再减 1 分钟）必须落在手机当前日，
        # 所以航班只能次日起飞。留空起飞日期时以前是「手机当天」，触发点落到
        # 前一天，prepare 会把所有候选判成「提醒窗口不在手机当前日期」，
        # 一键运行必然报错 —— 这里直接补成次日。
        window_day = device_date(dev)
        if not travel_date:
            target_day = window_day + dt.timedelta(days=1)
            r.log(f"起飞前 24 小时窗口：未填起飞日期，自动按次日 {target_day} 搜索航班")
        elif target_day != window_day + dt.timedelta(days=1):
            raise UiError(f"起飞前 24 小时窗口的触发点必须落在手机当前日 {window_day}，"
                          f"起飞日期只能是次日 {window_day + dt.timedelta(days=1)}（当前填的是 {target_day}）。"
                          "留空即可自动取次日；想跑当天请改选「起飞前6小时」。")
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
    delay_minutes = max(1, min(360, int(delay_minutes)))

    mock = None
    real = None

    # ── 主路：直投 ─────────────────────────────────────────────
    if mode == "mock":
        mock = _run_mock(dev, r, lang=lang, wait_sec=wait_sec, delay=delay)
    else:
        from app.scenarios.scenario_flight_api import prepared_data
        if lead_hours not in (6, 24):
            raise UiError("值机提醒请选择起飞前6或24小时窗口")
        if target_day != device_date(dev) and lead_hours != 24:
            raise UiError("不自动换日，请使用手机当前测试日的航班")
        manual = dict(from_city=from_city, from_terminal=from_terminal, to_city=to_city,
                      to_terminal=to_terminal, from_code=from_code, to_code=to_code,
                      depart_hour=depart_hour, depart_minute=depart_minute,
                      arrive_hour=arrive_hour, arrive_minute=arrive_minute, checkin_table=checkin_table)
        from app.domain.flight_state import read_trips
        records = read_trips(dev)
        r.log("已只读检查原行程的首次入库、点击及关闭状态，不改写频控")
        with prepared_data(dev, r, day=target_day, number=flight_no, source=flight_source,
                           lead_hours=lead_hours, manual=manual, window_day=device_date(dev), records=records,
                           phase="delay" if delay else "checkin", delay_minutes=delay_minutes,
                           dep_city=dep_city, arr_city=arr_city) as plan:
            depart = plan["depart"]
            row = plan["row"]
            flight_no = plan["query"]["flightNo"]
            depart_hour, depart_minute = depart.hour, depart.minute
            result.update(flight_no=flight_no, depart_at=depart.strftime("%Y-%m-%d %H:%M"),
                          flight_source=flight_source, business_simulation=plan["business_simulation"])
            effective_delay = (plan["effective_depart"] - depart) // dt.timedelta(minutes=1)
            if delay:
                r.log(f"采用{'测试' if plan['business_simulation'] else '正式'}环境延误 {effective_delay} 分钟")
            real = _run_real(
                dev, r, lang=lang, target_day=depart.date(),
                depart_hour=depart_hour, depart_minute=depart_minute,
                lead_hours=lead_hours, flight_no=flight_no,
                from_city=row.get("FlightDepAirport") or row.get("FlightDep", ""),
                from_terminal=row.get("FlightHTerminal") or "",
                to_city=row.get("FlightArrAirport") or row.get("FlightArr", ""),
                to_terminal=row.get("FlightTerminal") or "",
                sender=sender, body=body, off_sec=off_sec, wait_sec=wait_sec, sms_writer=sms_writer,
                delay=delay, delay_minutes=effective_delay)
        result["server_restored"] = plan["server_restored"]
        result.update({k: v for k, v in real.items() if k not in ("card_texts", "card_hit")})

        if real and real.get("card_texts"):
            result["path"] = "sms"
            result["lang"] = real.get("lang", lang)
            if real.get("card_box"):
                result["card_box"] = real["card_box"]
            if real.get("card_keyword"):
                result["card_keyword"] = real["card_keyword"]
        else:
            detail = dev.shell("logcat -d | grep -E 'TAB.Flight|scene=flight|filter by|SmsDataPercept' | grep -v adbd | tail -25")
            raise UiError("航班短信已写入，但未识别到值机卡；保留原状态，不直投、不清缓存、不换日。\n"
                          + _sms_failure_hint(detail) + "\n" + detail[-2800:])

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
        if not r.confirm():
            raise UiError("航班短信卡片入库确认失败")
    else:
        ensure_home_before_confirm(dev, r)
        ok = r.confirm()
        if not ok:
            raise UiError(
                f"两条路都没在窗口内看到{shown_title}。"
                "①直投没被接住时看上面 inject 的返回值：新固件的 atomicbrain"
                " 裁掉了 .debug.DebugService，直投改走 DemoHost（com.example.tpk.client）"
                " 的 .RuleMockService，缺包会自动从共享盘装；"
                "②真实链路需要国内管线 persist.sys.fans.support=1（root 机会自动打开，"
                "打不开说明设备没有 root）。")
        shown = r.card_hint or "（自动识别确认）"

    dev.stayon(False)
    result["device_time_after"] = _run(dev, "date \"+%Y-%m-%d %H:%M:%S %Z\"")
    result["steps"] = r._no
    result["ok"] = True
    sms_path = ("短信感知＋测试 PUSH（服务端已恢复）" if result.get("business_simulation")
                else "短信感知＋正式环境航班数据")
    how = {"sms": sms_path, "mock": "mock 直投触发",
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
        from app.devices.phone_ctl import Device as _Device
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
