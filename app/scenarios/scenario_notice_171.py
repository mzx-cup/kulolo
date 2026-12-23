"""17.1 公告类卡片通用骨架：DemoHost 地区 Mock + Notice 真实拉取。

适用于同一套「改 Mock 地区 → 清 BRAIN → 拉 BRAIN → 等公告窗口 → 把系统时间
调到窗口中间 → 灭屏亮屏解锁看智慧建议」链路的四张公告卡：

| 卡片 | notice type | intentId |
|---|---|---|
| 交通管制预警 | ``traffic_warning`` | ``AITIPS_Traffic_Control`` |
| 交通恢复     | ``traffic_restore`` | ``AITIPS_Traffic_Control`` |
| 停水预警     | ``water_outage_warning`` | ``AITIPS_Water_Suspension`` |
| 停水恢复     | ``water_outage_restore`` | ``AITIPS_Water_Suspension`` |
| 停电恢复     | ``power_outage_restore`` | ``AITIPS_Power_outage``（规则 64381） |

与停电预警（``scenario_power_outage_171``）的差别只有两点：

1. 停电预警按**提前量**（24 / 72 小时，``startTime - showTime``）挑公告，还要看
   ``backgroundShared`` 决定用哪套底图；公告类没有提前量概念，只需要「show 到
   dismiss 这个展示窗口」，所以按**离本次探测日期最近**排序取前几条。
2. 停电预警一个地区只试一次；公告类把「换地区 + 换时间重试」做进循环里：
   同一份公告列表里取 2 条窗口；Mock 地区优先试 spec['fallback'] 里已知有数据的
   城市，某个城市拉不到公告或没出卡就自动换下一个城市 —— 实测公告数据按国家/城市
   分区，有的国家一条都没有。第一个城市才把 day_offsets 里的探测日期全试一遍，
   其余城市只试第一个日期，免得空数据城市把整轮时间耗光。公告卡偶尔也会因为
   launcher 轮播被上一张卡占住而不出，换一个时间点就能出来。
"""
from __future__ import annotations

import datetime as dt
import re
import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
from app.devices.fast_clock import restore_auto_time
from app.devices.phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError
from app.scenarios.scenario_birthday import (
    Runner,
    _prepare,
    _unlock_with_retries,
    ensure_home_before_confirm,
    set_system_datetime,
)
from app.scenarios.scenario_power_outage_171 import _open_dev_options, _set_field

_FIELDS = {"country": "et_mock_country", "county": "et_mock_county",
           "city": "et_mock_city", "area": "et_mock_area"}

# 一条公告的日志长相（TAB.BrainNoticeManager 打出来的 noticeItem[x]）：
#
#   noticeItem[0] type=traffic_warning intentId=transsion.intent.aitips.AITIPS_Traffic_
#   Control showTime=2026-11-21 12:00 dismissTime=2026-11-21 13:00 startTime=2026-11-21
#   14:00 endTime=null iconShared=true backgroundShared=true
#
# 注意 startTime / endTime 可能是 ``null``（交通管制预警就没有结束时间），
# 而且 traffic_restore 的 showTime→dismissTime 经常跨天（23:00 → 次日 00:00），
# 所以窗口起止一律带完整日期解析，不能只取时分。
_NOTICE = re.compile(
    r"type=(?P<type>[A-Za-z_]+)\b[^\n]*?"
    r"showTime=(?P<show>\d{4}-\d\d-\d\d \d\d:\d\d)"
    r"\s+dismissTime=(?P<dismiss>\d{4}-\d\d-\d\d \d\d:\d\d)"
    r"\s+startTime=(?P<start>\d{4}-\d\d-\d\d \d\d:\d\d|null)"
    r"(?:\s+endTime=(?P<end>\d{4}-\d\d-\d\d \d\d:\d\d|null))?", re.I)

# 一轮场景里最多真的去「调时间 + 灭屏亮屏」试几次。每试一次大约 40 秒（调时间
# 一次 3s、灭屏亮屏解锁 5s、认卡 7~10s，失败还要再补 2 轮认卡），所以上限 6
# 次≈4 分钟；再往上加对成功率没有帮助，只是把用户晾在进度条前。
MAX_TRIES = 6

# 每个 Mock 地区最多占用的探卡次数：一个城市有公告数据却没出卡时试 2 次
# （实测第 2 次亮屏命中率高很多）就该换下一个城市，不能把全局 6 次都耗在一个
# 城市上、让后面的备选城市没机会被试到。
REGION_TRIES = 2

# 最多换几个 Mock 地区。每换一个都要重走一遍调试页表单（4 个字段逐个改 + 收起
# 键盘）；空数据城市一次 refresh 约 1~2 分钟，10 个城市约 15 分钟，仍在看门狗内。
MAX_REGIONS = 10


def _pick_windows(logs: str, notice_type: str | tuple[str, ...], probe_day: dt.date,
                  limit: int = 2) -> list[tuple[dt.datetime, dt.datetime, dt.datetime | None]]:
    """从 logcat 里挑出这一类公告的展示窗口，按「离探测日期最近」排序。

    为什么不按 startTime 取最新（停电预警是那样做的）：公告列表是测试环境一次性
    返回的一批数据，可能横跨好几周；取最新会把手机时间拨到很久以后，卡片反而因为
    「不是今天」渲染不出来。取离本次探测日最近的那条，才是「这一天的公告」。
    """
    accepted = {notice_type.lower()} if isinstance(notice_type, str) else {
        item.lower() for item in notice_type}
    seen = set()
    windows = []
    for match in _NOTICE.finditer(logs):
        if (match.group("type") or "").strip().lower() not in accepted:
            continue
        show = dt.datetime.strptime(match.group("show"), "%Y-%m-%d %H:%M")
        dismiss = dt.datetime.strptime(match.group("dismiss"), "%Y-%m-%d %H:%M")
        if show >= dismiss:
            continue
        key = (show, dismiss)
        if key in seen:
            continue
        seen.add(key)
        start_s = (match.group("start") or "").strip().lower()
        start = (None if start_s == "null" else
                 dt.datetime.strptime(start_s, "%Y-%m-%d %H:%M"))
        windows.append((show, dismiss, start))
    windows.sort(key=lambda item: abs((item[0].date() - probe_day).days))
    return windows[:limit]


def _pull_brain(dev: Device, r: Runner, width: int, height: int, *,
                index: int, probe_day: dt.date, notice_type: str | tuple[str, ...],
                wait_sec: int, clean_core: bool) -> list:
    """清数据 → 拉 BRAIN → 轮询日志，返回这一类公告的候选窗口（可能为空）。"""
    r.step(f"清数据并拉 BRAIN（地区 {index}，日期 {probe_day}）")
    dev.shell("logcat -c")
    if clean_core:
        dev.shell("am force-stop com.transsion.atomicbrain")
        # 只重启 BRAIN 进程，绝不清 com.transsion.atomiccore：实测清一次会让
        # TACS 的 getImportantCardConfig 从 5 掉到 0，之后所有卡都发不出来，
        # 只能重启手机才能恢复。
    # 模拟器的「清 BRAIN 数据」只跳到系统应用详情页；pm clear 才是真的清。
    if "Success" not in dev.shell("pm clear com.transsion.atomicbrain"):
        raise UiError("清 BRAIN 数据失败")
    _open_dev_options(dev, width, height)
    dev.tap_node(dev.find(rid="btn_call_tds"))
    started = time.monotonic()
    deadline = started + wait_sec
    found: list = []
    while time.monotonic() < deadline:
        r.check()
        logs = dev.shell("logcat -d -v time -s TAB.BrainNoticeManager:I TAB.NoticeApiClient:I "
                         "TAB.NoticeDataRepository:I TAB.NoticeAreaProvider:I "
                         "TAB.NoticeAreaFilter:I")
        scheduled = re.findall(r"schedule delayMs=(\d+)", logs)
        if scheduled:
            # 多轮调度日志里以最后一条为准，按系统实际排期顺延。
            deadline = max(deadline, started + min(180, int(scheduled[-1]) / 1000 + 35))
        r.tick(max(0, int(deadline - time.monotonic())))
        found = _pick_windows(logs, notice_type, probe_day)
        if found:
            break
        # 前 12 秒没结果不代表没数据：拉 BRAIN 冷启动要先等 refresh 缓存过期重拉，
        # 这条日志常来自上一轮未完成的拉取。只有在本轮 refreshCachedNotices start
        # 之后才出现的「本轮已结束」信号才算数，且等够 12 秒。
        if time.monotonic() - started >= 12:
            refresh_start = logs.rfind("refreshCachedNotices start")
            finished = max(logs.rfind("getCachedNotices wait done"),
                           logs.rfind("fetch error"))
            if finished > refresh_start >= 0:
                # 本轮拉取已经结束，只是没有这一类公告；别再等满 wait_sec。
                time.sleep(1)
                logs = dev.shell("logcat -d -v time -s TAB.BrainNoticeManager:I")
                found = _pick_windows(logs, notice_type, probe_day)
                break
        time.sleep(3)
    return found


def _probe_card(dev: Device, r: Runner, keywords, hint: str,
                confirm_fn=None) -> object | None:
    """灭屏亮屏解锁后认卡；没认到就再灭屏亮屏一次，最多 3 轮。

    为什么允许重试：公告卡出来后 launcher 要几十秒才把它排进「智慧建议」轮播，
    第一轮常常只看到旁边那张（比如早安卡 / 省电卡）。再灭一次屏能强制小部件重排，
    实测第二次亮屏后命中率高很多。
    """
    r.card_hint = hint
    r.pre_hit = None
    rounds = 3 if confirm_fn is None else 1
    for attempt in range(rounds):
        if attempt:
            r.log(f"没认出卡片，换一次灭屏亮屏再试（第 {attempt + 1} 轮）")
        dev.key(KEY_HOME)
        dev.key(223)   # KEYCODE_SLEEP
        time.sleep(2)
        dev.key(KEY_WAKEUP)
        time.sleep(1)
        _unlock_with_retries(dev, r, 3)
        ensure_home_before_confirm(dev, r)
        if confirm_fn is not None:
            # 交给服务端的 90 秒识别循环；它自己有「清缓存重来」的重试链。
            return True if r.confirm() else None
        hit = card_probe.find_card_anywhere(dev, keywords, log=r.log)
        if hit is not None:
            return hit
    return None


def run_notice(dev: Device | None = None, emit=None, *, spec: dict,
               country: str = "PH", county: str = "", city: str = "Rizal",
               area: str = "", wait_sec: int = 35, control=None,
               confirm_fn=None, ask_fn=None) -> dict:
    """跑一张公告卡。``spec`` 见各 scenario_*_171 模块顶部的 SPEC 常量。"""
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
    wait_sec = max(20, min(60, int(wait_sec)))
    notice_type = spec["notice_type"]
    keywords = tuple(spec["keywords"])

    r.step("安装或检查原子化模拟器")
    card_inject.ensure_demo_host(dev, r)
    width, height = _prepare(dev, r)
    # 探测日取宿主机日期，不取设备日期：上一个场景会把设备时间留在目标日期
    # （比如 2026-06-21），跟着设备走会让探测日一轮一轮漂到很远的过去，而公告
    # 数据是按「当前日期往前推」筛的，漂远了就一条都拉不到。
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

        # fallback 只写要覆盖的字段（country / city），缺的沿用用户填的值。
        # prefer_fallback=True 时先试 fallback 再试用户填的地区：实测公告数据按国家
        # 分区（交通只有 NG、停水只有 TZ、停电只有 PH），用户填错国家就一条都拉不到，
        # 而每换一个地区要重填整张表单 ~20 秒，所以已知地区优先。
        regions: list[dict] = []
        for patch in spec.get("fallback") or ():
            merged = {**values, **patch}
            if merged not in regions:
                regions.append(merged)
        # 默认 fallback 优先（公告数据按国家分区，用户填错国家就一条都拉不到）；
        # spec 里显式 prefer_fallback=False 时才先试用户填的地区。
        if spec.get("prefer_fallback") is False:
            regions.insert(0, values)
        elif values not in regions:
            regions.append(values)
        regions = regions[:MAX_REGIONS]
        failures: list[str] = []
        tries = 0
        pulls = 0
        for index, region in enumerate(regions, 1):
            r.check()
            r.step("测试地区 {}/{}：{} / {}".format(
                index, len(regions), region["country"],
                region["city"] or region["county"] or region["area"]))
            region_tries = 0
            try:
                _open_dev_options(dev, width, height)
                for name, rid in _FIELDS.items():
                    r.check()
                    _set_field(dev, rid, region[name])
                width, height = dev.screen_size()
                dev.swipe(width // 2, height * 80 // 100, width // 2, height * 35 // 100)
                dev.tap_node(dev.find(rid="btn_save_dev_options"))
                r.ok("Mock 地区：{}".format(region))
            except UiError as exc:
                failures.append("{} / {}：Mock 地区设置失败（{}）".format(
                    region["country"], region["city"] or region["county"], exc))
                r.log(failures[-1] + "，切换下一地区")
                continue

            # 第一个城市把所有探测日期都试一遍（原来"停水卡换日期重试"的行为）；
            # 备选城市只试第一个日期，把时间留给"换城市"。
            offsets = tuple(spec.get("day_offsets") or (0, 1))
            if index > 1:
                offsets = offsets[:1]
            for day_offset in offsets:
                if tries >= MAX_TRIES or region_tries >= REGION_TRIES:
                    break
                r.check()
                probe_day = base_day + dt.timedelta(days=day_offset)
                set_system_datetime(dev, r, probe_day, 6, 50)
                try:
                    windows = _pull_brain(dev, r, width, height, index=index,
                                          probe_day=probe_day, notice_type=notice_type,
                                          wait_sec=wait_sec, clean_core=pulls > 0)
                    pulls += 1
                except UiError as exc:
                    failures.append("{} / {}：清数据失败（{}）".format(
                        region["country"], region["city"] or region["county"], exc))
                    r.log(failures[-1] + "，切换下一地区")
                    break
                if not windows:
                    failures.append("{} / {}：{} 无公告数据（{}）".format(
                        region["country"], region["city"] or region["county"],
                        probe_day, notice_type))
                    r.log(failures[-1] + "，换下一个探测日期")
                    continue
                for window in windows:
                    if tries >= MAX_TRIES or region_tries >= REGION_TRIES:
                        break
                    tries += 1
                    region_tries += 1
                    show, dismiss, start = window
                    midpoint = (show + (dismiss - show) / 2).replace(
                        second=0, microsecond=0)
                    r.ok("展示窗口：{} 至 {}；{}".format(
                        show, dismiss,
                        f"开始 {start}" if start else "无开始时间"))
                    set_system_datetime(dev, r, midpoint.date(),
                                        midpoint.hour, midpoint.minute)
                    r.step("灭屏、亮屏并解锁，检查智慧建议")
                    hit = _probe_card(dev, r, keywords, spec["hint"], confirm_fn)
                    if hit is not None:
                        r.shot(spec["label"])
                        completed = True
                        return {"ok": True, "path": "notice",
                                "notice_type": notice_type[0] if isinstance(notice_type, tuple) else notice_type,
                                "showTime": str(show), "dismissTime": str(dismiss),
                                "startTime": str(start) if start else "",
                                "device_time": str(midpoint), "mock": region,
                                "tries": tries,
                                "summary": "{} 实卡已确认".format(spec["label"])}
                    failures.append("{} / {} / {}：公告已排期但未识别到实卡".format(
                        region["country"], region["city"] or region["county"],
                        midpoint))
                    r.log(failures[-1] + "，换下一个时间窗口")
            if tries >= MAX_TRIES:
                break
        raise UiError("各地各时间点均未出卡：" + "；".join(failures))
    finally:
        # 成功时保留展示窗口内的设备时间，让刚出的卡继续留在智慧建议；
        # 失败时恢复自动校时，避免把后续场景留在错误日期。
        if original_auto_time == "1" and not completed:
            restore_auto_time(dev, log=r.log)
