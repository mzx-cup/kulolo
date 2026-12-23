"""火车：SmsMock 写入、感知器入库、调时出卡；改签保留两趟行程。"""
import datetime as dt
import re
import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.domain.train_routes as train_routes
import app.devices.transfer_apps as transfer_apps
from app.devices.phone_ctl import DailyQuotaFull, Device, KEY_HOME, UiError
from app.scenarios.scenario_birthday import Runner, _prepare, set_system_datetime, device_date
from app.scenarios.scenario_train_gate_api import (
    TRAIN_INTENT_ID, CloudTrainUnavailable, post, select_train, dispatch, pause, trip_delay, published_gate,
)
from app.devices.sms_mock import insert_sms, require_root
from app.domain.trip_environment import ensure_fans_pipeline, is_fans_rom, uses_test_cloud


def query_trip(number, station, day, *, needs_gate=False, production=False):
    query = {"trainStation": station, "depdate": day, "trainNumber": number, "status": "dep"}
    response = (post("/api/train/status", query, production=True) if production
                else post("/api/train/status", query))
    item, depart = select_train(response, number, day)
    if item.get("trainCancelled") is True or item.get("train_cancelled") is True:
        raise UiError(f"{number} 已取消")
    if trip_delay(item)[0]:
        raise UiError(f"{number} 当前晚点，无法按计划时刻验证出卡")
    if needs_gate and not published_gate(item):
        raise UiError(f"{number} 尚未公布检票口")
    if (depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES)).date().isoformat() != day:
        raise UiError(f"{number} 写短信窗口跨日")
    return depart


# 发件人必须跟 fans 状态走（反编译 TrainUtils.saveTrainData 的门）：
#   fans=1 → 只认 12306；fans=0 → 发 12306 会打 "not fans rom,but 12306 train" 直接丢。
def _sender(dev):
    return "12306" if is_fans_rom(dev) else "10690300"


def booking_body(number, station, depart, change=False):
    action = "改签成功" if change else "购票成功"
    return (f"【12306】谢淼{action},{depart.month}月{depart.day}日{number}次,"
            f"{station}站{depart:%H:%M}开。详情点击」s.12306.cn/s/y/TEST")


def set_clock(dev, r, at):
    if at.date() != device_date(dev):
        raise UiError("当前车次触发窗口跨日，已停止；频控验证不自动更换测试日")
    set_system_datetime(dev, r, at.date(), at.hour, at.minute, at.second)


def _trip_saved(logs, number):
    """手机已把这趟行程解析进 TRAIN_SET。

    云端车次状态不可用时手机不会再打 `parseTrainStatus: data=`（实测 2026-12-18：
    只有 saveTrainData + refreshTrainStatus + fetchTrainStatus:onSuccess status=FAILED），
    但行程确实入库、卡片也照样会出（实测 G12 卡在 status=FAILED 下正常出现）。
    """
    lines = logs.splitlines()
    return (any(f"saveTrainData:trainNo={number} " in line for line in lines)
            and any(f"refreshTrainStatus:trainNo={number} " in line for line in lines))


def _status_note(logs):
    if "fetchTrainStatus:onSuccess status=FAILED" in logs:
        return "云端车次状态 FAILED（火车正晚点接口未启用），卡片不含检票口/晚点信息"
    if "fetchTrainStatus:onError" in logs or "SSLHandshakeException" in logs:
        return "手机拉取云端车次状态失败（网络或证书），卡片可能不含检票口/晚点信息"
    return "未见到云端车次状态回包，卡片可能不含检票口/晚点信息"


def wait_parsed(dev, r, number, depart, allow_cache=False):
    """等短信被感知器解析入库，返回是否成功。

    allow_cache=True 时，撞上「saveTrainData:has cache」不抛错、直接返回 False，
    由调用方删旧短信 + 把 TRAIN_SET 过期清理后重写一条；默认把 has cache 也
    当失败抛错（单发一条短信的调试路径）。
    """
    end = time.monotonic() + 40
    expected = depart.strftime("%Y-%m-%d %H:%M")
    logs = ""
    while time.monotonic() < end:
        r.check()
        logs = dev.shell(
            "logcat -d | grep -E 'TAB.TrainChinaUtils|TAB.TrainUtils' | grep -v adbd | tail -180")
        for line in logs.splitlines():
            if ('parseTrainStatus: data=' in line and f'\"train_no\":\"{number}\"' in line
                    and expected in line):
                r.ok(f"{number} 行程已由短信解析入库并查询到车次状态")
                return True
        # 去重只看车次号、不看日期（反编译 TrainUtils.saveTrainData 确认）：
        # TRAIN_SET 里只要还留着同车次的旧行程，新短信就会被整条丢掉。
        if any("saveTrainData:has cache" in line and number in line
               for line in logs.splitlines()):
            if allow_cache:
                return False
            raise UiError(
                f"TRAIN_SET 里已有 {number}（saveTrainData 去重只看车次号、不看日期），"
                f"新短信被丢弃：{logs[-1200:]}")
        if _trip_saved(logs, number):
            r.ok(f"{number} 行程已由短信解析入库（{_status_note(logs)}）")
            return True
        pause(r, 2)
    raise UiError(f"未确认 {number} 短信被解析入库：{logs[-1600:]}")


# 撞 has cache 时的自愈次数（与 scenario_train_card 的 _MAX_DAY_TRIES 同量级）。
_MAX_PARSE_TRIES = 3

# 写短信要落在「发车前 6 小时内」，否则 saveTrainData 不入库。
WRITE_LEAD_MINUTES = 181


# 云端车次接口整体不可用时的兜底车次（实测 2026-12-18，X6765 4426913000852154）：
# 云端 status=FAILED 时手机照样走 checkTrain:replayMain → sendTrainIntent 出卡，
# 卡片只有车次/车站/发车时间，没有检票口和晚点信息。所以「出发提醒」「接驳」可以
# 离线兜底，「改签」「检票口」不行（必须读云端的真实班次与检票口）。
OFFLINE_TRIP = ("G12", "上海虹桥")
OFFLINE_LEAD = dt.timedelta(hours=4)
OFFLINE_EARLIEST = dt.time(3, 30)    # 写短信窗口 = 发车前 181 分钟，不能跨日
OFFLINE_LATEST = dt.time(23, 30)

_OFFLINE_HINT = {
    "first": "可在参数里把「云端不可用时离线兜底」打开继续出卡。",
    "transfer": "可在参数里把「云端不可用时离线兜底」打开继续出卡。",
    "change": "改签要云端给出两趟真实班次，离线兜底不适用，请等接口恢复。",
    "gate": "检票口验证必须读云端公布的检票口，离线兜底不适用，请等接口恢复。",
}


def device_now(dev):
    raw = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    try:
        return dt.datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError as exc:
        raise UiError(f"无法解析设备时间：{raw!r}") from exc


def offline_trip(dev, day, r, *, number="", station=""):
    """云端不可用时的兜底车次。

    车次/车站沿用用户填的（没填就用 G12 上海虹桥），发车时刻取「手机当前时间 + 4 小时」
    并夹在当天 03:30~23:30，保证写短信窗口（发车前 181 分钟）和出卡窗口都落在手机当前测试日。
    """
    number = (number or OFFLINE_TRIP[0]).strip().upper()
    station = (station or OFFLINE_TRIP[1]).strip()
    now = device_now(dev)
    if now.date() != day:
        now = dt.datetime.combine(day, dt.time(0, 0))
    depart = now + OFFLINE_LEAD
    depart += dt.timedelta(minutes=(10 - depart.minute % 10) % 10)
    depart = depart.replace(second=0, microsecond=0)
    depart = min(max(depart, dt.datetime.combine(day, OFFLINE_EARLIEST)),
                 dt.datetime.combine(day, OFFLINE_LATEST))
    r.log(f"离线兜底车次：{number} {station} {depart:%Y-%m-%d %H:%M} 发车（手机当前 {now:%H:%M}）")
    return number, station, depart


def write_and_parse(dev, r, number, station, depart):
    """写购票短信并确认入库；撞 has cache 时自愈后重写。

    自愈走 scenario_train_card 里那套（反编译 + 真机验过的）流程：
    先删收件箱里同车次的旧短信（不删的话清理完会立刻被重新解析入库），
    再把系统时间推到发车后 400 天派发 TIME_TICK，
    借 checkTrain 自己的「发车超过 1 小时」规则把残留行程裁掉。
    """
    import app.scenarios.scenario_train_card as train

    write_at = depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES)
    for attempt in range(1, _MAX_PARSE_TRIES + 1):
        if attempt > 1:
            train._wipe_train_sms(dev, r, train_no=number)
            if not train._purge_train_set(dev, r, depart):
                r.log("残留行程没能清掉，本轮重发大概率还会撞 has cache")
            # 这里不能走 set_clock()：它带「不允许跨日」的频控保护，而清理流程
            # 刚把设备时间推到了发车后 400 天，必然跨日。
            set_system_datetime(dev, r, write_at.date(), write_at.hour, write_at.minute)
            dev.shell("logcat -c")
            r.step(f"重新写入 {number} 购票短信（第 {attempt}/{_MAX_PARSE_TRIES} 次）")
        insert_sms(dev, r, sender=_sender(dev), body=booking_body(number, station, depart))
        if wait_parsed(dev, r, number, depart, allow_cache=True):
            return
        r.log(f"TRAIN_SET 里已有 {number}（去重只看车次号、不看日期），"
              f"删掉收件箱里的旧短信、把时间推到发车 400 天后触发过期清理，再重发一条新短信")
    raise UiError(
        f"连续 {_MAX_PARSE_TRIES} 次都撞上「saveTrainData:has cache trainNo={number}」。\n"
        "TrainUtils.saveTrainData 的去重只看 train_no、不看日期（反编译确认），"
        "只要 TRAIN_SET 里还留着同车次的旧行程，新短信就会被丢掉。\n"
        f"adb shell content query --uri content://sms --projection _id:body 看还有没有含 {number} 的短信；"
        "adb shell logcat -d | grep 'checkTrain: TRAIN_SET size=' 看残留条数。")


def _check_dispatch(dev, r, number, depart):
    """只认本轮短信写入后，目标火车提醒的 TACS 日限或前序车次占位。"""
    rejection = card_inject._daily_rejection(dev, TRAIN_INTENT_ID)
    if rejection and rejection != r.train_limit_baseline:
        raise DailyQuotaFull("手机已拦截火车提醒：达到当日下发上限")
    if not depart:
        return False
    # 前一趟车还没发车时，感知器只处理最早的行程。保留已写入的短信，
    # 在当前车次发车前最后一分钟再派发一次，不计作跨日重试。
    logs = dev.shell_timeout("logcat -d -s TAB.TrainChinaUtils:I | tail -100", timeout=5) or ""
    suffix = r" trainNo=" + re.escape(number) + r"\b"
    if (re.search("checkTrain:skip later fans trip" + suffix, logs)
            and not re.search("checkTrain:replayMain sent" + suffix, logs)):
        target = depart - dt.timedelta(minutes=1)
        r.log(f"前一趟车仍在展示，切到 {target:%H:%M} 再检查 {number}")
        set_clock(dev, r, target)
        dispatch(dev, r, "TIME_TICK")
        return True
    return False


def watch(dev, r, number, wait_sec, transfer=False, *, depart=None):
    keywords = ("火车将发车", "The train will depart", "سيغادر القطار") if transfer else (number,)
    dev.key(KEY_HOME)
    end = time.monotonic() + max(60, int(wait_sec))
    retry_at = depart
    while time.monotonic() < end:
        r.check()
        if depart and _check_dispatch(dev, r, number, retry_at):
            retry_at = None
        hit = card_probe.find_card_fast(dev, keywords, log=r.log)
        if hit:
            return hit
        time.sleep(1)
    if depart:
        _check_dispatch(dev, r, number, None)
    raise UiError(f"短信已写入并调时，未在智慧建议中识别到 {number} {'接驳' if transfer else '出行'}卡")


def select_sms_trip(day, r, *, kind, number="", station="", other="", origin="", destination="", production=False):
    window = dt.timedelta(hours=3)
    day_text = day.isoformat()
    if not (origin or destination) and (number or station):
        if not (number and station):
            raise UiError("请同时填写车次和出发站，或留空自动选车。")
        depart = query_trip(number, station, day_text, needs_gate=kind == "gate", production=production)
        if kind != "change":
            return number, station, depart, "", None
        if not other or other == number:
            raise UiError("请填写不同的改签车次，或在按路线查询中填写出发地和目的地。")
        new_depart = query_trip(other, station, day_text, production=production)
        if not depart < new_depart <= depart + window:
            raise UiError("请选择晚于第一班、且在第一班发车后3小时内的改签班次")
        return number, station, depart, other, new_depart

    checked = {}

    def eligible(row):
        pair = row["no"], row["from_station"]
        if pair not in checked:
            r.check()
            try:
                checked[pair] = query_trip(*pair, day_text, needs_gate=kind == "gate", production=production)
            except CloudTrainUnavailable:
                raise
            except UiError as exc:
                r.log(f"跳过 {pair[0]} {pair[1]}，{exc}")
                checked[pair] = None
        return checked[pair]

    for rows in train_routes.candidate_batches(day, r, number=number, origin=origin, destination=destination):
        for row in rows:
            depart = eligible(row)
            if depart is None:
                continue
            chosen, boarding = row["no"], row["from_station"]
            if kind != "change":
                return chosen, boarding, depart, "", None
            for replacement in rows:
                if (replacement["from_station"] != boarding or replacement["no"] == chosen
                        or (other and replacement["no"] != other)):
                    continue
                new_depart = eligible(replacement)
                if new_depart and depart < new_depart <= depart + window:
                    return chosen, boarding, depart, replacement["no"], new_depart
    scope = (f"{origin or '任意出发地'} → {destination or '任意目的地'}"
             if origin or destination else "上海及全国其他铁路枢纽")
    condition = {"gate": "已公布检票口的车次", "change": "同站且间隔不超过 3 小时的两趟列车"}.get(kind, "可触发卡片的车次")
    raise UiError(f"{day} {scope} 暂未找到{condition}。")


def run(dev=None, emit=None, *, kind="first", train_no="", changed_train_no="",
        train_station="", travel_date="", day_offset=0, wait_sec=60,
        dep_city="", arr_city="", trigger_app="", drop_other="1",
        offline_fallback="1",
        control=None, confirm_fn=None, ask_fn=None):
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.preserve_frequency = True
    require_root(dev)
    ensure_fans_pipeline(dev, r)
    from app.domain.trip_environment import ensure_prod_cloud
    ensure_prod_cloud(dev, r)
    if int(day_offset or 0):
        raise UiError("短信频控验证不允许自动顺延日期，请使用手机当前测试日期")
    day = dt.date.fromisoformat(travel_date) if travel_date else device_date(dev)
    if day != device_date(dev):
        raise UiError("短信频控验证要求行程与手机当前测试日一致，不自动换日")
    allow_offline = str("1" if offline_fallback is None else offline_fallback).strip().lower() not in (
        "0", "false", "no", "off", "关", "否")
    try:
        number, train_station, depart, other, new_depart = select_sms_trip(
            day, r, kind=kind, number=train_no.strip().upper(), station=train_station.strip(),
            other=changed_train_no.strip().upper(), origin=dep_city.strip(), destination=arr_city.strip(),
            production=True,
        )
    except CloudTrainUnavailable as exc:
        if not allow_offline or kind not in ("first", "transfer"):
            raise UiError(f"{exc}。{_OFFLINE_HINT.get(kind, '请等接口恢复。')}") from exc
        number, train_station, depart = offline_trip(
            dev, day, r, number=train_no.strip().upper(), station=train_station.strip())
        other, new_depart = "", None
        r.step(f"云端车次接口不可用（{exc}），改用离线兜底车次 {number} {train_station} "
               f"{depart:%H:%M}：只凭 12306 短信出卡，卡片不含检票口与晚点信息")
    r.ok(f"选定 {number} {train_station} {depart:%H:%M} 发车")
    # 接驳卡还有第二道门：TrainChinaUtils.maybeSendTransferRide 进来先查
    # PMUtils.isAppInstalled，滴滴/支付宝都没装就打 transferRide:skip no
    # didi/alipay 直接 return，卡永远不出来 —— 跟 fans 无关。这里是唯一
    # 能在真实链路里把 App 装上去的地方（直投那条路走 transfer_apps.resolve）。
    page = ""
    if kind == "transfer":
        r.step("准备接驳 App（真实链路两个都没装就不出卡）")
        page = transfer_apps.ensure_real(dev, r, trigger_app, drop_other)
    _prepare(dev, r)
    r.log("保留展示记录和频控；同车次的陈旧行程会在写短信前自愈清理")
    set_clock(dev, r, depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES))
    dev.shell("logcat -c")
    if kind == "first":
        r.train_limit_baseline = card_inject._daily_rejection(dev, TRAIN_INTENT_ID)
    r.step(f"使用 SmsMock 方法写入 {number} 购票短信")
    write_and_parse(dev, r, number, train_station, depart)
    set_clock(dev, r, depart - dt.timedelta(minutes=180))
    dispatch(dev, r, "TIME_TICK")
    if kind == "transfer":
        r.step(f"等待 {number} 出发接驳卡")
        set_clock(dev, r, depart - dt.timedelta(minutes=90))
        dispatch(dev, r, "TIME_TICK")
        hit = watch(dev, r, number, wait_sec, transfer=True)
    else:
        r.step(f"确认第一趟 {number} 出行卡")
        hit = watch(dev, r, number, wait_sec, depart=depart if kind == "first" else None)
    if kind == "change":
        r.step(f"保留第一趟，使用 SmsMock 方法写入 {other} 改签短信")
        insert_sms(dev, r, sender=_sender(dev), body=booking_body(other, train_station, new_depart, True))
        wait_parsed(dev, r, other, new_depart)
        # 10:00/11:00 的例子在10:01仅距第二班59分钟；按实际双行程窗口判断。
        switch_at = max(depart + dt.timedelta(minutes=1), new_depart - dt.timedelta(hours=3))
        r.step(f"第一班发车后切换至 {switch_at:%H:%M}，检查改签行程")
        set_clock(dev, r, switch_at)
        dispatch(dev, r, "TIME_TICK")
        hit = watch(dev, r, other, wait_sec)
    r.pre_hit = hit
    r.shot("火车改签" if kind == "change" else "火车出行")
    if not r.confirm():
        raise UiError("火车卡片确认入库失败")
    result = {"ok": True, "kind": kind, "path": "sms_mock", "train_no": number,
              "changed_train_no": other if kind == "change" else None,
              "card_text": " / ".join(hit.texts), "steps": r._no,
              "summary": "已通过 SmsMock 写入、短信感知和调时触发火车卡：" + " / ".join(hit.texts)}
    if kind == "transfer":
        result["trigger_app"] = trigger_app or "auto"
        result["page_used"] = page
    return result
