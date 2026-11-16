"""验证改签短信能否出卡（改签走同一个 saveTrainBooking 链路）。

用法：python tools\\_tmp_train_change.py [HH:MM]
"""
from __future__ import annotations

import datetime as dt
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from card_probe import card_area_texts, find_widget  # noqa: E402
from phone_ctl import Device  # noqa: E402
from scenario_birthday import Runner  # noqa: E402
from scenario_courier import ensure_write_sms, insert_sms  # noqa: E402

SERIAL = "ASALE3741B000022"
SENDER = "10690300"
BODY = "【12306】莓兔冻改签成功,10月27日G3357次,重庆北站18:40开。详情点击】s.12306.cn/s/y/CHANGE"


def _log(msg: str) -> None:
    print(msg, flush=True)


def grab(d: Device, pattern: str) -> list[str]:
    out = d.shell(f"logcat -d | grep -E '{pattern}' | grep -v adbd | tail -60")
    return [ln for ln in out.splitlines() if ln.strip()]


def dispatch_tick(d: Device) -> None:
    d.shell(
        "am start-foreground-service --user 0 "
        "-n com.example.tpk.client/.RuleMockService "
        '-a core.intent.action.DISPATCH_EVENT '
        '--es data_type TIME_TICK --es action_type listener --es json_data "{}"'
    )


def main() -> None:
    hh, mm = (15, 40)
    if len(sys.argv) > 1:
        hh, mm = (int(x) for x in sys.argv[1].split(":"))
    import fast_clock

    d = Device(serial=SERIAL)
    r = Runner(d, _log)
    d.log = r.log
    _log("== 清 TRAIN_SET ==")
    d.shell(
        "am start-foreground-service --user 0 "
        "-n com.example.tpk.client/.RuleMockService "
        '-a core.intent.action.DISPATCH_EVENT '
        '--es data_type CLEAR_TRAIN_CHECK --es action_type listener --es json_data "{}"'
    )
    time.sleep(3)
    ensure_write_sms(d, r)
    _log("== 10月27日 12:25 写改签短信 ==")
    _log(f"set -> {fast_clock.set_datetime(d, dt.date(2026, 10, 27), 12, 25, log=_log)}")
    d.shell("logcat -c")
    insert_sms(d, r, sender=SENDER, body=BODY,
               when=dt.datetime(2026, 10, 27, 12, 24), restricted=True)
    time.sleep(12)
    for ln in grab(d, "SmsRegex|TrainUtils"):
        _log("   " + ln[:250])
    _log(f"== 跳到 {hh:02d}:{mm:02d} 发 TIME_TICK ==")
    _log(f"set -> {fast_clock.set_datetime(d, dt.date(2026, 10, 27), hh, mm, log=_log)}")
    d.shell("logcat -c")
    dispatch_tick(d)
    time.sleep(8)
    hits = grab(d, "TrainUtils|checkTrain|AITIPS_Train|TpkServiceCard")
    for ln in hits[-18:]:
        _log("   " + ln[:250])
    d.shell("input keyevent KEYCODE_WAKEUP")
    time.sleep(0.6)
    d.key(3)
    time.sleep(2)
    nodes = d.dump()
    box = find_widget(nodes)
    _log(f"widget box={box} texts={card_area_texts(nodes, box) if box else []}")


if __name__ == "__main__":
    main()
