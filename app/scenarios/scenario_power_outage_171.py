"""17.1 菲律宾停电公告：DemoHost 地区 Mock + Notice 真实拉取。"""
from __future__ import annotations

import datetime as dt
import re
import shlex
import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
from app.devices.fast_clock import restore_auto_time
from app.devices.phone_ctl import KEY_BACK, KEY_HOME, KEY_WAKEUP, Device, UiError
from app.scenarios.scenario_birthday import (
    Runner,
    _prepare,
    _unlock_with_retries,
    ensure_home_before_confirm,
    set_system_datetime,
)


_NOTICE = re.compile(
    r"type=power_outage_warning\b[^\n]*?showTime=(\d{4}-\d\d-\d\d \d\d:\d\d)"
    r"\s+dismissTime=(\d{4}-\d\d-\d\d \d\d:\d\d)"
    r"\s+startTime=(\d{4}-\d\d-\d\d \d\d:\d\d)"
    r"[^\n]*?backgroundShared=(true|false)", re.I)
_FIELDS = {"country": "et_mock_country", "county": "et_mock_county",
           "city": "et_mock_city", "area": "et_mock_area"}
CARD_KEYWORDS = ("停电预警", "Outage Alert", "Power Outage Alert",
                 "Please prepare backup power")
# 截图中实际可读的 Mercalco 测试行。先尝试前端填的地区，再逐个换这些城市。
# 其它工作表只看得到标签，不能从标签猜 County/City/Area。
FALLBACK_REGIONS = (
    {"country": "PH", "county": "", "city": "Rizal", "area": ""},
    {"country": "PH", "county": "", "city": "San Pablo City", "area": ""},
    {"country": "PH", "county": "", "city": "Nagcarlan", "area": ""},
)


def _set_field(dev: Device, rid: str, value: str) -> None:
    # 优先使用 Gboard，拼音组合态由写入校验和语言切换处理。
    ime = "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME"
    if ime in dev.shell("ime list -s").splitlines():
        if dev.shell("settings get secure default_input_method").strip() != ime:
            dev.shell("ime set " + ime)
    if value and not re.fullmatch(r"[A-Za-z0-9 .,'/-]+", value):
        raise UiError(f"Mock 字段包含 adb input 不支持的字符：{value!r}")
    for attempt in range(3):
        if _write_mock_field(dev, rid, value, switch_language=bool(value) and attempt == 1):
            return
    actual = dev.find(rid=rid).text or ""
    raise UiError(f"Mock 字段 {rid} 写入失败：期望 {value!r}，实际 {actual!r}")


def _write_mock_field(dev: Device, rid: str, value: str, *, switch_language: bool) -> bool:
    node = dev.find(rid=rid)
    current = node.text or ""
    if current == value or (not value and current.startswith("请输入")):
        return True
    dev.tap_node(node, settle=0.5)
    if dev.find(rid=rid).attrs.get("focused") != "true":
        _hide_keyboard(dev)
        return False
    if switch_language:
        # 直接写 secure subtype 不会切换 Gboard 已打开的拼音键盘。
        # Ctrl+Space 实际切换键盘语言，避免英文留在候选区，收键盘时被丢弃。
        dev.shell("input keycombination 113 62")
        time.sleep(0.35)
    # Ctrl+A 清整段，包括旧值里的换行；MOVE_END 只到当前行末，删不干净。
    dev.shell("input keycombination 113 29")
    dev.shell("input keyevent 67")
    # 切语言后部分输入法会吞掉 Ctrl+A；再从末尾清一次，防止 PH→PNG 之类残留。
    if not current.startswith("请输入"):
        dev.shell("input keyevent 123")
        dev.shell("input keyevent " + " ".join(["67"] * (len(current) + 2)))
    if value:
        # adb input text uses %s for spaces. Restrict to table text supported by it.
        dev.shell("input text " + shlex.quote(value.replace(" ", "%s")))
        # 等输入事件落到控件再收键盘，避免返回键抢在英文提交之前。
        time.sleep(0.35)
    _hide_keyboard(dev)
    actual = dev.find(rid=rid).text or ""
    return actual == value or (not value and actual.startswith("请输入"))


def _hide_keyboard(dev: Device) -> None:
    """收起软键盘。

    调试页有 4 个输入框，adb 的 tap 打的是绝对坐标：键盘一弹起来就盖住下半页，
    「设置MOCK属性」和下面那排清理/拉起按钮全被压在键盘底下，点不到。
    input text 之后必须先把键盘收掉再找下一个控件。
    """
    for _ in range(3):
        shown = dev.shell("dumpsys input_method | grep mInputShown") or ""
        if "mInputShown=true" not in shown:
            return
        dev.key(KEY_BACK)
        time.sleep(0.4)


def _open_dev_options(dev: Device, width: int, height: int) -> None:
    """打开调试页，并确保「环境配置」那一段滚进视口。

    多数机型 am start 后调试页就停在顶部（scenario_train_gate_api 直接
    wait_nodes(rid="rb_test") 就能命中）。但 LK7k 上这个 CloudActivity 是
    ScrollView，打开时停在页面中部：rb_prod / rb_test / 感知服务Flag 全在视口外，
    直接等 rb_test 会一路超时（实测 15s 报超时，当前界面还是 NotificationShade）。
    所以先 dump 一次做判断，找不到就把内容往下拉（手指从上往下滑），最多试 4 次。
    """
    # 新 ROM 默认关闭 atomic 日志；三个公告场景依赖 Notice 时间窗日志。
    dev.shell("settings put global atomic_log_state 1")
    dev.shell("setprop debug.tran.logd.limitation 0")
    for tag in ("BrainNoticeManager", "NoticeApiClient", "NoticeDataRepository",
                "NoticeAreaProvider", "NoticeAreaFilter"):
        dev.shell(f"setprop log.tag.TAB.{tag} I")
    dev.shell(f"am start -W -n {card_inject.DEMO_HOST_ACTIVITY}")
    dev.wait_focus("CloudActivity", timeout=15)
    for _ in range(4):
        nodes = dev.dump()
        if dev.find_opt(nodes=nodes, rid="rb_test") is not None:
            return
        dev.swipe(width // 2, height * 35 // 100, width // 2, height * 85 // 100)
        time.sleep(0.3)
    raise UiError(f"调试页滚到顶部后仍找不到 rb_test。当前界面：{dev.focus()}")


def _notice_window(logs: str, lead_hours: int) -> tuple[dt.datetime, dt.datetime, dt.datetime] | None:
    windows = []
    for match in _NOTICE.finditer(logs):
        show_s, dismiss_s, start_s, shared_s = match.groups()
        show, dismiss, start = (
            dt.datetime.strptime(s, "%Y-%m-%d %H:%M")
            for s in (show_s, dismiss_s, start_s))
        lead = (start - show).total_seconds() / 3600
        # 17.1 日志实测：24 小时背景共享，72 小时使用水龙头底图。
        if (show < dismiss and abs(lead - lead_hours) < 0.02
                and (shared_s.lower() == "true") == (lead_hours == 24)):
            windows.append((show, dismiss, start))
    # 测试环境会返回过期公告；优先选起始时间最新的可用公告。
    return max(windows, key=lambda item: item[2]) if windows else None


def run(dev: Device | None = None, emit=None, *, country="PH", county="",
        city="Rizal", area="", wait_sec=35, lead_hours=72,
        control=None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    version = dev.shell("getprop ro.tranos.version").strip()
    if not re.search(r"(?:^|[^0-9])17\.1(?:\.|$)", version):
        raise UiError(f"此卡只支持 17.1，当前 ro.tranos.version={version or '未知'}")
    values = {"country": str(country).strip().upper(), "county": str(county).strip(),
              "city": str(city).strip(), "area": str(area).strip()}
    if not values["country"] or not (values["county"] or values["city"] or values["area"]):
        raise UiError("请填国家码和至少一个 County / City / Area")
    if int(lead_hours) not in (24, 72):
        raise UiError("停电预警提前量只能是 24 或 72 小时")
    lead_hours = int(lead_hours)
    wait_sec = max(20, min(60, int(wait_sec)))

    r.step("安装或检查原子化模拟器")
    card_inject.ensure_demo_host(dev, r)
    # 先亮屏解锁：调试页只有在屏幕醒了、且不在锁屏/通知栏上时才点得到控件。
    # 之前的实现直接 am start 就去等 rb_test，屏幕灭着的时候 15 秒必然超时。
    width, height = _prepare(dev, r)
    base_day = dt.date.today()
    original_auto_time = dev.shell("settings get global auto_time").strip()
    completed = False
    try:
        r.step("打开调试功能并切换测试环境")
        _open_dev_options(dev, width, height)
        test = dev.find(rid="rb_test")
        if test.attrs.get("checked") != "true":
            dev.tap_node(test)
        if dev.find(rid="rb_test").attrs.get("checked") != "true":
            raise UiError("测试环境未选中")

        regions = [values]
        regions.extend(p for p in FALLBACK_REGIONS if p not in regions)
        failures = []
        for index, region in enumerate(regions, 1):
            r.check()
            r.step(f"测试地区 {index}/{len(regions)}：{region['country']} / {region['city'] or region['county'] or region['area']}")
            try:
                _open_dev_options(dev, width, height)
                for name, rid in _FIELDS.items():
                    r.check()
                    _set_field(dev, rid, region[name])
                width, height = dev.screen_size()
                dev.swipe(width // 2, height * 80 // 100, width // 2, height * 35 // 100)
                dev.tap_node(dev.find(rid="btn_save_dev_options"))
                r.ok(f"Mock 地区：{region}")
            except UiError as exc:
                failures.append(f"{region['country']}/{region['city']}: Mock 地区设置失败（{exc}）")
                r.log(failures[-1] + "，切换下一地区")
                continue
            dev.shell("logcat -c")

            window = None
            day_offsets = (2, 1, 0, 3) if lead_hours == 24 else (0, 1, 2, 3)
            for attempt, day_offset in enumerate(day_offsets):
                r.check()
                probe_day = base_day + dt.timedelta(days=day_offset)
                set_system_datetime(dev, r, probe_day, 6, 50)
                r.step(f"清数据并拉 BRAIN（地区 {index}，日期 {probe_day}）")
                dev.shell("logcat -c")
                if attempt:
                    dev.shell("am force-stop com.transsion.atomicbrain")
                # 模拟器的「清 BRAIN 数据」只跳到系统应用详情；pm clear 执行实际清理。
                if "Success" not in dev.shell("pm clear com.transsion.atomicbrain"):
                    raise UiError("清 BRAIN 数据失败")
                _open_dev_options(dev, width, height)
                dev.tap_node(dev.find(rid="btn_call_tds"))
                deadline = time.monotonic() + wait_sec
                pull_started = time.monotonic()
                while time.monotonic() < deadline:
                    r.check()
                    logs = dev.shell("logcat -d -v time -s TAB.BrainNoticeManager:I TAB.NoticeApiClient:I TAB.NoticeDataRepository:I TAB.NoticeAreaProvider:I TAB.NoticeAreaFilter:I")
                    scheduled = re.search(r"schedule delayMs=(\d+)", logs)
                    if scheduled:
                        deadline = max(deadline, pull_started + min(180, int(scheduled[1]) / 1000 + 35))
                    r.tick(max(0, int(deadline - time.monotonic())))
                    window = _notice_window(logs, lead_hours)
                    if window:
                        break
                    if ("getCachedNotices wait done" in logs
                            or "fetch error" in logs):
                        # 本轮拉取已经结束；没有对应提前量，尽快换日期/地区。
                        time.sleep(1)
                        logs = dev.shell("logcat -d -v time -s TAB.BrainNoticeManager:I")
                        window = _notice_window(logs, lead_hours)
                        break
                    time.sleep(3)
                if window:
                    break
            if window is None:
                failures.append(f"{region['country']}/{region['city']}: 无 {lead_hours} 小时公告窗口")
                r.log(failures[-1] + "，切换下一地区")
                continue

            show, dismiss, start = window
            midpoint = (show + (dismiss - show) / 2).replace(second=0, microsecond=0)
            r.ok(f"{lead_hours} 小时展示窗口：{show} 至 {dismiss}；停电开始 {start}")
            set_system_datetime(dev, r, midpoint.date(), midpoint.hour, midpoint.minute)
            r.step("灭屏、亮屏并解锁，检查智慧建议")
            dev.key(KEY_HOME)
            dev.key(223)  # KEYCODE_SLEEP
            time.sleep(2)
            dev.key(KEY_WAKEUP)
            time.sleep(1)
            _unlock_with_retries(dev, r, 3)
            ensure_home_before_confirm(dev, r)
            r.card_hint = "停电预警"
            r.pre_hit = None
            if r.confirm_fn is None:
                # 直接运行模块时 Runner.confirm() 默认返回 True；先拿到实卡。
                r.pre_hit = card_probe.find_card_anywhere(
                    dev, CARD_KEYWORDS, log=r.log)
            if r.pre_hit is not None or (r.confirm_fn is not None and r.confirm()):
                r.shot(f"17.1 停电预警 {lead_hours} 小时")
                completed = True
                return {"ok": True, "path": "notice", "lead_hours": lead_hours,
                        "showTime": str(show), "dismissTime": str(dismiss),
                        "startTime": str(start), "device_time": str(midpoint),
                        "mock": region, "summary": f"17.1 停电预警 {lead_hours} 小时实卡已确认"}
            failures.append(f"{region['country']}/{region['city']}: 公告已排期但未识别到实卡")
            r.log(failures[-1] + "，切换下一地区")
        raise UiError("各地区均未出卡：" + "；".join(failures))
    finally:
        # 成功时保留展示窗口内的设备时间，让刚出的卡继续留在智慧建议；
        # 失败时恢复自动校时，避免把后续场景留在错误日期。
        if original_auto_time == "1" and not completed:
            restore_auto_time(dev, log=r.log)
