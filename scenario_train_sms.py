"""火车：SmsMock 写入、感知器入库、调时出卡；改签保留两趟行程。"""
import datetime as dt
import time

import card_probe
import train_routes
import transfer_apps
from phone_ctl import Device, KEY_HOME, UiError
from scenario_birthday import Runner, _prepare, set_system_datetime, device_date
from scenario_train_gate_api import post, select_train, dispatch, pause
from sms_mock import insert_sms, require_root
from trip_environment import ensure_fans_pipeline, ensure_test_environment, is_fans_rom


def query_trip(number, station, day):
    response = post("/api/train/status", {"trainStation": station, "depdate": day,
                                         "trainNumber": number, "status": "dep"})
    _, depart = select_train(response, number, day)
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
        pause(r, 2)
    raise UiError(f"未确认 {number} 短信被解析入库：{logs[-1600:]}")


# 撞 has cache 时的自愈次数（与 scenario_train_card 的 _MAX_DAY_TRIES 同量级）。
_MAX_PARSE_TRIES = 3

# 写短信要落在「发车前 6 小时内」，否则 saveTrainData 不入库。
WRITE_LEAD_MINUTES = 181


def write_and_parse(dev, r, number, station, depart):
    """写购票短信并确认入库；撞 has cache 时自愈后重写。

    自愈走 scenario_train_card 里那套（反编译 + 真机验过的）流程：
    先删收件箱里同车次的旧短信（不删的话清理完会立刻被重新解析入库），
    再把系统时间推到发车后 400 天派发 TIME_TICK，
    借 checkTrain 自己的「发车超过 1 小时」规则把残留行程裁掉。
    """
    import scenario_train_card as train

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


def watch(dev, r, number, wait_sec, transfer=False):
    keywords = ("火车将发车", "The train will depart", "سيغادر القطار") if transfer else (number,)
    dev.key(KEY_HOME)
    end = time.monotonic() + max(60, int(wait_sec))
    while time.monotonic() < end:
        r.check()
        hit = card_probe.find_card_fast(dev, keywords, log=r.log)
        if hit:
            return hit
        time.sleep(1)
    raise UiError(f"短信已写入并调时，未在智慧建议中识别到 {number} {'接驳' if transfer else '出行'}卡")


def _pick_trip(rows, day, r, after=None, window=None):
    """从 12306 候选里挑一班测试接口认的、且写短信窗口不跨日的车次。

    12306 是公开余票库，测试服务只覆盖其中一部分车次（/api/train/status
    查不到会抛错），所以必须逐个用测试接口验一遍，再按发车时刻挑第一条
    满足窗口的。after 给改签用：必须晚于原车次；window 是最大间隔。
    """
    usable = []
    for row in rows:
        try:
            depart = query_trip(row["no"], row["from_station"], day.isoformat())
        except UiError as exc:
            r.log(row['no'] + ' 测试接口没有当天计划，跳过：' + str(exc))
            continue
        if (depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES)).date() != day:
            r.log(row['no'] + ' 发车 %02d:%02d 太早，写短信窗口会跨日，跳过' % (depart.hour, depart.minute))
            continue
        if after is not None:
            if not depart > after:
                continue
            if window is not None and depart > after + window:
                continue
        usable.append((row, depart))
    if not usable:
        return None, None
    # 12306 的第一条常是 05:53 的早班，写短信要退到凌晨 02:52、出卡也在凌晨，
    # 观测和频控都容易踩坑。优先挑 08:00~21:00 发车的，找不到再退回最早那条。
    for row, depart in usable:
        if 8 <= depart.hour <= 21:
            return row, depart
    return usable[0]


def run(dev=None, emit=None, *, kind="first", train_no="G12", changed_train_no="G14",
        train_station="上海虹桥", travel_date="", day_offset=0, wait_sec=60,
        dep_city="", arr_city="", trigger_app="", drop_other="1",
        control=None, confirm_fn=None, ask_fn=None):
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.preserve_frequency = True
    require_root(dev)
    ensure_fans_pipeline(dev, r)
    # 接驳卡还有第二道门：TrainChinaUtils.maybeSendTransferRide 进来先查
    # PMUtils.isAppInstalled，滴滴/支付宝都没装就打 transferRide:skip no
    # didi/alipay 直接 return，卡永远不出来 —— 跟 fans 无关。这里是唯一
    # 能在真实链路里把 App 装上去的地方（直投那条路走 transfer_apps.resolve）。
    page = ""
    if kind == "transfer":
        r.step("准备接驳 App（真实链路两个都没装就不出卡）")
        page = transfer_apps.ensure_real(dev, r, trigger_app, drop_other)
    if int(day_offset or 0):
        raise UiError("短信频控验证不允许自动顺延日期，请使用手机当前测试日期")
    day = dt.date.fromisoformat(travel_date) if travel_date else device_date(dev)
    if day != device_date(dev):
        raise UiError("短信频控验证要求行程与手机当前测试日一致，不自动换日")
    number, other = train_no.strip().upper(), changed_train_no.strip().upper()
    dep_city, arr_city = (dep_city or "").strip(), (arr_city or "").strip()
    searched = []
    if dep_city and arr_city:
        # 用户填了「始发站/终点站」：按站对去 12306 查当天真实车次，逐个用测试
        # 接口验一遍再挑。填了车次号就只在搜索结果里优先它，不会拿别条线路的
        # 车次顶替（以前只认 train_no + train_station，换个城市就是查不到）。
        r.step(f"按站对查 12306 真实车次：{day} {dep_city} → {arr_city}")
        # 多取一些：测试接口只覆盖其中一部分车次，且第 1 条常是 05:53 的早班，
        # 取 8 条的话经常凑不出一个白天发车的可用班次。
        searched = train_routes.search(day, dep_city, arr_city, limit=40)
        if not searched:
            raise UiError(f"12306 没有查到 {dep_city} → {arr_city} 当天（{day}）的车次，请换一对车站或日期")
        r.log("12306 候选：" + train_routes.describe(searched, limit=12))
        if number and any(row["no"].upper() == number for row in searched):
            searched.sort(key=lambda row: row["no"].upper() != number)
        number = ""
    if not number:
        if searched:
            row, depart = _pick_trip(searched, day, r)
            if row is None:
                raise UiError(f"12306 查到 {dep_city} → {arr_city} 当天车次，但测试接口没有可用班次或写短信窗口跨日："
                              + train_routes.describe(searched, limit=8))
            number, train_station = row["no"], row["from_station"]
            r.ok(f"自动选中 {number} {train_station} {depart:%H:%M} 发车")
        else:
            r.step(f"查询真实车次：{day} {number}")
            depart = query_trip(number, train_station, day.isoformat())
    else:
        r.step(f"查询真实车次：{day} {number}")
        depart = query_trip(number, train_station, day.isoformat())
    new_depart = None
    if kind == "change":
        if searched:
            row2, new_depart = _pick_trip(searched, day, r, after=depart, window=dt.timedelta(hours=3))
            if row2 is None:
                raise UiError(f"12306 候选里没有晚于 {number}（{depart:%H:%M}）且 3 小时内的改签车次，请换一对车站或手填改签车次")
            other = row2["no"]
        else:
            if number == other:
                raise UiError("改签必须使用不同车次，以新增第二趟行程")
            new_depart = query_trip(other, train_station, day.isoformat())
        if not depart < new_depart <= depart + dt.timedelta(hours=3):
            raise UiError("请选择晚于第一班、且在第一班发车后3小时内的改签班次")
    ensure_test_environment(dev, r)
    _prepare(dev, r)
    r.log("保留展示记录和频控；同车次的陈旧行程会在写短信前自愈清理")
    set_clock(dev, r, depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES))
    dev.shell("logcat -c")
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
        hit = watch(dev, r, number, wait_sec)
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
