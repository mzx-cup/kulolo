"""火车卡片场景（12306 短信 → atomicbrain 火车提醒卡）。

四条子流程在真机上验证过的情况（Infinix X6765 / Android 17 / 非 FANS ROM）：

  首次展示    ✅ 出卡 —— 短信入库 + 把系统时间调到「发车前 3 小时」的那一整分钟，
              再手动派发一次 TimeTickEvent，桌面「智慧建议」小部件出现
              「G3357 / 重庆北 → 成都东 / 18:40」。
  改签        ✅ 出卡 —— 走同一条 saveTrainBooking 入库链路，短信正文换成
              「改签成功」，日期换成新行程即可。
  待出行接驳  ❌ 出不来 —— `AITIPS_Transfer_Ride` 只由 `TrainChinaCardPublisher.sendTransferRide`
              发出，而它的唯一上游 `TrainChinaUtils.syncFansTripCards` 挂在
              `TrainChinaUtils.checkTrainOnWorker` 里；`EventManager.onBusEvent(TimeTickEvent)`
              用 `shouldRunChinaTrainPipeline()`（就是 `return IS_FANS_ROM`）在两者之间分流，
              非 FANS ROM 永远走 `TrainUtils.checkTrain`，China 那条线一步都不会执行。
              所以本模块会先探测 FANS 开关，能跑就跑，跑不了直接给出原因，不假装成功。
  退票/停运   ❌ 同理 —— `TrainChinaUtils.removeRefundedTrain` / `cancelTrainData` 全被
              同一个开关门控；而且按产品文档，延误/取消本来就只出灵动岛、不入智慧建议。

## 两个必须知道的反直觉点（都是真机试出来的）

1. **发件人不能写 12306。** `TrainUtils.saveTrainData` 的分支是
   「非 FANS ROM 且发件人 ∈ FANS_SENDER_SET → 打日志后 return」，而
   `FANS_SENDER_SET` 里唯一硬编码的成员就是 `12306`。也就是说在这台机器上，
   发件人填 12306 会被丢掉，填别的号码反而能入库。
2. **触发时刻是发车前 3 小时，不是文档写的 3 小时以外的任何值。**
   `checkTrain` 里 `v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)`：
   `v13` 为真才判 `depart-6h`（主卡）和 `depart-4h`（检票口），
   `!v13` 才判 `depart-3h`（走 `sendIndiaTrainIntent`，但渲染出来的还是
   `AITIPS_Train_Reminder`，文案与主卡一致）。所以「3 小时」这个数字恰好与
   FANS 无关，是本任务能跑通的关键。

## 时间轴（发车 18:40 为例）

    12:25  写短信（必须在发车前 6 小时之内，否则 saveTrainData 不入库）
    15:40  派发 TimeTickEvent → checkTrain 命中 depart-3h → 出卡

命令行：
    python scenario_train_card.py --kind first
    python scenario_train_card.py --kind change
    python scenario_train_card.py --kind transfer
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import time

import card_probe
from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError
from scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    ensure_home_before_confirm,
    set_system_datetime,
)
from scenario_courier import ensure_write_sms, insert_sms

# ── 卡片文案（真机 dump 实测）────────────────────────────────────────────
CARD_KEYWORDS = (
    "重庆北", "成都东", "G3357",
    "火车", "出发提醒", "Train", "列车", "车次", "出行",
    "محطة", "قطار", "رحلة",
)

# ── 12306 官方班次参数（重庆北 → 成都东，每天 18:40 开）──────────────────
DEPART_HOUR = 18
DEPART_MINUTE = 40
TRAIN_NO = "G3357"
FROM_STATION = "重庆北"
TO_STATION = "成都东"

# 发件人按 ROM 版本分（反编译 k() 的 per-trip 门确认）：
#   * FANS ROM（persist.sys.fans.support=1）→ 用 `12306`。因为 k() 里
#     `FANS_SENDER_SET.contains(senderId)` 为假就整条跳过 s0（主卡/接驳卡都不发），
#     而 FANS_SENDER_SET 硬编码只有 `12306`。
#   * 非 FANS ROM → 用 `10690300`。因为非 FANS 时发件人=12306 会被
#     `saveTrainData:not fans rom,but 12306 train.` 直接丢弃。
SENDER_FANS = "12306"
SENDER_NON_FANS = "10690300"
DEFAULT_SENDER = SENDER_NON_FANS

# 出卡时刻：发车前 3 小时（见模块注释第 2 点）
LEAD_MINUTES = 180
# 出卡时刻按卡片类型不同（对齐用户给的触发说明）：
#   first/change = 发车前 3 小时（180min，国际线 sendIndiaTrainIntent 时机）；
#   transfer（接驳卡）= 发车前 90 分钟（90min，2.6.2：时间调到发车前 90min 后锁屏亮屏）。
# 接驳卡在 FANS 国内线由 TrainChinaUtils.maybeSendTransferRide 在「临近发车」触发，
# 180min 太早，得推到 90min 才能命中。
LEAD_BY_KIND = {"first": 180, "change": 180, "transfer": 90}

# 重复触发要求换到新的一天：感知器按 date 增量扫，同一天的短信不会二次派发
DEFAULT_DAY_OFFSET = 0

CHECK_WINDOW_SEC = 25

# 撞上「saveTrainData:has cache」时换几天重试（同车次同发车时间会被判重）
_MAX_DAY_TRIES = 5

# ── 短信正文模板（用户指定，命中 brain 的 struct_train_cn_trip_generic 正则）──
BODY_FIRST = (
    "【12306】莓兔冻购票成功，{month}月{day}日{train_no}次06车11C二等座，"
    "{from_station}站{depart_time}开往{to_station}站。铁警提示与详情: s.12306.cn/s/y/CFshrT"
)
BODY_CHANGE = (
    "【12306】莓兔冻改签成功,{month}月{day}日{train_no}次,{from_station}站{depart_time}开。"
    "详情点击】s.12306.cn/s/y/CHANGE"
)
BODY_REFUND = (
    "【12306】莓兔冻的{month}月{day}日{train_no}次4车14号车票退票成功。"
    "水号43337000022026071412010614RE。"
)

# ── 内部动作 ────────────────────────────────────────────────────────────
CORE_ACTION = "core.intent.action.DISPATCH_EVENT"
MOCK_COMPONENT = "com.example.tpk.client/.RuleMockService"

CARD_TITLE_KEYWORDS = {"first": "首次展示", "change": "改签", "transfer": "待出行接驳"}


def _shq(value: str) -> str:
    """shell 单引号转义（短信正文里的半角冒号由 insert_sms 负责转义）。"""
    return "'" + value.replace("'", "'\\''") + "'"


def _run(dev: Device, cmd: str) -> str:
    return dev.shell(cmd)


def _dispatch(dev: Device, data_type: str, payload: str = "{}") -> str:
    """派发一个 mock 事件（TIME_TICK / CLEAR_TRAIN_CHECK 等）。

    必须走 `com.example.tpk.client/.RuleMockService`：
    `com.transsion.atomicbrain/.debug.DebugService` 会报
    ``Error: Not found; no service started``。
    """
    return _run(
        dev,
        "am start-foreground-service --user 0 "
        f"-n {MOCK_COMPONENT} "
        f'-a {CORE_ACTION} '
        f'--es data_type {data_type} --es action_type listener '
        f"--es json_data {_shq(payload)}",
    )


def _fans_rom(dev: Device) -> bool:
    """国内火车管线（TrainChinaUtils）总开关。"""
    return _run(dev, "getprop persist.sys.fans.support").strip() == "1"


def _log_tail(dev: Device, pattern: str, lines: int = 40) -> list[str]:
    out = _run(
        dev,
        f"logcat -d | grep -E {_shq(pattern)} | grep -v adbd | tail -{lines}",
    )
    return [ln for ln in out.splitlines() if ln.strip()]


_RE_USAGE = re.compile(r"isAbilityMatch:usage=(\d+)")


def _target_depart(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(DEPART_HOUR, DEPART_MINUTE))


def _body_for(kind: str, day: dt.date) -> str:
    tpl = {"first": BODY_FIRST, "change": BODY_CHANGE, "transfer": BODY_FIRST}[kind]
    return tpl.format(
        month=day.month,
        day=day.day,
        train_no=TRAIN_NO,
        from_station=FROM_STATION,
        to_station=TO_STATION,
        depart_time=f"{DEPART_HOUR:02d}:{DEPART_MINUTE:02d}",
    )


def _card_visible(dev: Device, r: Runner):
    hit = card_probe.find_card_fast(dev, CARD_KEYWORDS, log=r.log)
    if hit is not None:
        r.log(f"桌面已出现火车卡片：「{hit.text}」（关键词 {hit.keyword}）")
    return hit


def _watch_card(dev: Device, r: Runner, window_sec: int = CHECK_WINDOW_SEC):
    deadline = time.monotonic() + window_sec
    while True:
        r.check()
        hit = _card_visible(dev, r)
        if hit is not None:
            return hit
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        r.tick(max(1, int(round(left))))
        if left > 1.2:
            time.sleep(min(0.4, left - 1.0))


def _pick_day(dev: Device, r: Runner, day_offset: int) -> dt.date:
    """挑一个「今天之后最早一天」来安排行程。

    为什么必须是未来日期：检票口（CHECK_IN_GATE）要靠 refreshTrainStatus 向
    12306 查实时数据，只有尚未发车的未来车次才查得到 gate；把行程排在今天
    （或过去）时 gate 恒为空，检票口卡就出不来。所以最早取「明天」
    （今天 11/13 → 11/14），再按 day_offset 往后加。系统时间也会随之调到该日，
    因为 write_at / trigger 都由 depart = 发车日 18:40 推算。
    """
    base = _device_date(dev) + dt.timedelta(days=1)  # 今天之后最早一天
    return base + dt.timedelta(days=int(day_offset or 0))


def _next_weekday(day: dt.date) -> dt.date:
    """撞上 has cache 时往后挪一天（跳过周末，火车卡按工作日演示更像真实场景）。"""
    nxt = day + dt.timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += dt.timedelta(days=1)
    return nxt


def _device_date(dev: Device) -> dt.date:
    raw = _run(dev, "date '+%Y-%m-%d'").strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if not m:
        raise UiError(f"无法解析设备日期：{raw!r}")
    return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def run(
    dev: Device | None = None,
    emit=None,
    *,
    kind: str = "first",
    day_offset: int = DEFAULT_DAY_OFFSET,
    wait_sec: int = CHECK_WINDOW_SEC,
    control: dict | None = None,
    confirm_fn=None,
    ask_fn=None,
) -> dict:
    if kind not in CARD_TITLE_KEYWORDS:
        raise UiError(f"未知的火车卡类型：{kind}（可选 {sorted(CARD_TITLE_KEYWORDS)}）")
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    result = {"kind": kind, "train_no": TRAIN_NO, "wait_sec": wait_sec}
    label = CARD_TITLE_KEYWORDS[kind]

    # 待出行接驳卡：先探开关，跑不了就明确报错，不假装成功
    if kind == "transfer" and not _fans_rom(dev):
        raise UiError(
            "待出行接驳卡（AITIPS_Transfer_Ride）只由 TrainChinaCardPublisher 发出，"
            "而它的上游 TrainChinaUtils.checkTrainOnWorker 被 "
            "EventManager.shouldRunChinaTrainPipeline()（= persist.sys.fans.support == \"1\"）"
            "整条拦掉。这台设备的 persist.sys.fans.support 是空的（非 FANS ROM），"
            "所以接驳卡出不来。首次展示卡与改签卡不受影响 —— 它们走 TrainUtils 那条国际线。"
        )

    r.step("检查短信写入权限（appops WRITE_SMS）")
    ensure_write_sms(dev, r)

    day = _pick_day(dev, r, day_offset)
    result["day"] = day.isoformat()
    body = _body_for(kind, day)
    depart = _target_depart(day)
    lead = LEAD_BY_KIND.get(kind, LEAD_MINUTES)
    trigger = depart - dt.timedelta(minutes=lead)
    result["depart"] = depart.strftime("%Y-%m-%d %H:%M")
    result["trigger"] = trigger.strftime("%Y-%m-%d %H:%M")

    # ① 清掉上一轮留在 MMKV 里的行程。
    #    两个坑：
    #    a) CLEAR_TRAIN_CHECK 走的是 TrainChinaUtils$Debug.clearTrainCheckData()，
    #       清的是 China 侧的 TRAIN_CHECK_DATA_CHINA；本机是非 FANS ROM，
    #       真正在用的是 TrainUtils 的 TRAIN_CHECK_DATA —— 清不到。
    #    b) TrainUtils.saveTrainData 的去重**只看 train_no、不看日期**
    #       （反编译 classes16.dex 字节 218-286：optString("train_no").equals(当前 train_no)
    #        就 "saveTrainData:has cache" 并 return），所以换一天写短信照样被拦。
    #    真正有效的清法是借 checkTrain 自己的过期清理：
    #    「当前时间 - 发车时间 > 1 小时」的行程会被从 TRAIN_SET 移除并写回 MMKV。
    r.step("尝试清理上一轮的火车记录（CLEAR_TRAIN_CHECK）")
    out = _dispatch(dev, "CLEAR_TRAIN_CHECK")
    if "Error" in out or "Exception" in out:
        r.log(f"提示：清理命令回显异常，继续执行（{out.strip()[:120]}）")
    time.sleep(1.5)

    # ② 写短信并等解析入库；撞上 has cache 就先把陈旧行程「过期清理」掉再试
    parsed = False
    parsed_depart_ms = None
    cached = False
    for attempt in range(1, _MAX_DAY_TRIES + 1):
        depart = _target_depart(day)
        lead = LEAD_BY_KIND.get(kind, LEAD_MINUTES)
        trigger = depart - dt.timedelta(minutes=lead)
        body = _body_for(kind, day)
        write_at = depart - dt.timedelta(hours=6, minutes=15)
        result["day"] = day.isoformat()
        result["depart"] = depart.strftime("%Y-%m-%d %H:%M")
        result["trigger"] = trigger.strftime("%Y-%m-%d %H:%M")

        if attempt > 1:
            # 把时间推到「所有残留行程都已发车超过 1 小时」之后，让 checkTrain 自己清空
            purge_at = depart + dt.timedelta(days=1)
            r.step(f"把时间推到 {purge_at:%m-%d %H:%M} 触发 TRAIN_SET 过期清理")
            set_system_datetime(dev, r, purge_at.date(), purge_at.hour, purge_at.minute)
            _run(dev, "logcat -c")
            _dispatch(dev, "TIME_TICK")
            time.sleep(4)

        r.step(f"系统时间调到 {write_at:%Y-%m-%d %H:%M}（先写短信，需在发车前 6 小时内）")
        set_system_datetime(dev, r, write_at.date(), write_at.hour, write_at.minute)

        # 只读本轮新增的日志，避免被上一轮的 saveTrainData 误导
        _run(dev, "logcat -c")

        sender = SENDER_FANS if _fans_rom(dev) else SENDER_NON_FANS
        r.step(f"写入 {kind} 短信（发件人 {sender}，行程 {day:%m-%d}）")
        try:
            insert_sms(
                dev, r,
                sender=sender,
                body=body,
                when=write_at,
                restricted=True,
            )
        except UiError as exc:
            raise UiError(f"写入火车短信失败：{exc}") from exc
        r.ok(f"正文：{body[:60]}…")

        r.step("等 atomicbrain 的短信感知器解析这条短信")
        deadline = time.monotonic() + 20
        cached = False
        while time.monotonic() < deadline:
            r.check()
            for ln in _log_tail(dev, "SmsRegexExtractManager|TrainUtils|TrainChinaUtils", lines=80):
                if "saveTrainData:has cache" in ln:
                    cached = True
                    break
                if "saveTrainData: departTime=" in ln:
                    parsed = True
                    m = re.search(r"departTime=(\d+)", ln)
                    if m:
                        parsed_depart_ms = int(m.group(1))
                    r.ok(ln.split("TAB.")[-1][:180])
                    break
                if "not fans rom,but" in ln:
                    raise UiError(
                        "短信被 atomicbrain 丢掉了：日志出现 "
                        "「saveTrainData:not fans rom,but 12306 train.」。"
                        "这条分支的触发条件是「FANS ROM 且发件人属于 FANS_SENDER_SET」，"
                        "而 FANS_SENDER_SET 里硬编码的成员正是 12306 —— "
                        f"所以发件人要用 {sender}。"
                    )
            if parsed or cached:
                break
            r.tick(max(1, int(deadline - time.monotonic())))
            time.sleep(1.0)
        if parsed:
            break
        if cached and attempt < _MAX_DAY_TRIES:
            r.log(
                f"TRAIN_SET 里已有 {TRAIN_NO}（去重只看车次号、不看日期），"
                "先做一次过期清理再重试"
            )
            continue
        break

    if not parsed:
        if cached:
            raise UiError(
                f"连续 {_MAX_DAY_TRIES} 次都撞上「saveTrainData:has cache trainNo={TRAIN_NO}」。\n"
                "TrainUtils.saveTrainData 的去重只看 train_no、不看日期（反编译确认），"
                "所以只要 TRAIN_SET 里还留着同车次的旧行程，新短信就会被丢掉。\n"
                "清它的唯一可靠办法是让 checkTrain 按「发车超过 1 小时」自动移除："
                "把系统时间推到旧行程发车 1 小时之后，再派发一次 TIME_TICK。\n"
                "如果上一趟发车时间还没到，就只能换车次，或等时间自然走过。"
            )
        tail = "\n".join(_log_tail(dev, "SmsRegex|TrainUtils|TrainChinaUtils|SmsDataPercept", 20))
        raise UiError(
            "没能确认短信被解析入库（没看到 saveTrainData: departTime=）。\n"
            f"最近的感知器日志：\n{tail}"
        )

    # ④ 走到出卡时刻（first/change 发车前 3 小时；transfer 发车前 90 分钟），再手动派发 TimeTickEvent
    # 优先用短信实际解析出的发车时刻（saveTrainData: departTime=）—— 它才和 brain 的 90min/3h 时间窗对齐。
    if parsed_depart_ms:
        depart = dt.datetime.fromtimestamp(parsed_depart_ms / 1000)
        trigger = depart - dt.timedelta(minutes=lead)
    r.step(f"系统时间调到 {trigger:%H:%M}（发车前 {lead} 分钟）")
    set_system_datetime(dev, r, trigger.date(), trigger.hour, trigger.minute)
    # 接驳卡（transfer）按 2.6.2：时间到位后要「锁屏再亮屏」才触发 maybeSendTransferRide
    if kind == "transfer":
        r.step("锁屏再亮屏（接驳卡需息屏唤醒触发）")
        dev.key(223)  # KEYCODE_SLEEP，比 POWER 更确定
        time.sleep(1.2)
        dev.key(KEY_WAKEUP)
        time.sleep(1.0)
    r.step("派发 TimeTickEvent 驱动 checkTrain()")
    out = _dispatch(dev, "TIME_TICK")
    if "Error" in out or "Exception" in out:
        r.log(f"提示：TimeTickEvent 回显异常（{out.strip()[:120]}）")

    # ⑤ 等 checkTrain 命中
    r.step("等 checkTrain 命中并生成卡片")
    deadline = time.monotonic() + 15
    fired = False
    while time.monotonic() < deadline:
        r.check()
        for ln in _log_tail(dev, "checkTrain|AITIPS_Train|TpkServiceCard", lines=60):
            if "checkTrain: TRAIN_SET size=0" in ln:
                raise UiError(
                    "checkTrain 执行了但 TRAIN_SET 是空的 —— 短信没入库。"
                    "常见原因：写短信的时刻离发车超过 6 小时，或被 "
                    "has cache / not fans rom 分支拦掉。"
                )
            if "AITIPS_Train_Reminder" in ln and (
                "onCardTrigger" in ln or "updateServiceInfo" in ln
            ):
                fired = True
                r.ok(ln.split("TAB.")[-1][:180])
                break
        if fired:
            break
        r.tick(max(1, int(deadline - time.monotonic())))
        time.sleep(1.0)
    if not fired:
        r.log("提示：没在日志里抓到出卡记录，直接看桌面有没有卡片")

    # ⑥ 回桌面盯卡
    _prepare(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    dev.stayon(True)
    r.step(f"回桌面智慧建议小部件实时检查（{wait_sec} 秒）")
    hit = _watch_card(dev, r, wait_sec)
    if hit is not None:
        r.pre_hit = hit
        r.shot(f"火车卡片 · {label}")

    r.step(f"确认火车卡片（{label}）是否出现")
    if not r.confirm():
        raise UiError(
            f"没确认到{label}卡片。首次展示卡与改签卡需要"
            f"「短信已入库 + 系统时间处于发车前 {lead} 分钟那一分钟」两个条件；"
            "接驳卡需要 FANS ROM，本机不满足。"
        )
    ensure_home_before_confirm(dev, r)
    r.ok(f"{label}卡片已确认")

    result["dismissed"] = None
    result["device_time_after"] = _run(dev, "date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。已写入 12306 {label}短信（{TRAIN_NO} {FROM_STATION}→{TO_STATION} "
        f"{depart:%H:%M}），桌面应出现火车提醒卡片。"
    )
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="火车卡片场景（12306 短信）")
    ap.add_argument("--kind", choices=sorted(CARD_TITLE_KEYWORDS), default="first")
    ap.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET)
    ap.add_argument("--wait-sec", type=int, default=CHECK_WINDOW_SEC)
    ap.add_argument("--serial", default=None, help="设备序列号（接了多台时必须指定）")
    args = ap.parse_args()
    try:
        run(
            dev=Device(serial=args.serial) if args.serial else None,
            emit=_cli_emit,
            kind=args.kind,
            day_offset=args.day_offset,
            wait_sec=args.wait_sec,
        )
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
