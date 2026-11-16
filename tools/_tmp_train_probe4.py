"""火车卡真机验证（第二版，复用 scenario_courier 的短信注入）。

反编译结论（关键）：
  TrainUtils.checkTrain() 由 EventManager.onBusEvent(TimeTickEvent) 每分钟驱动；
  命中条件：把 (departMs - 6h) 按 "yyyy-MM-dd HH_mm" 格式化后 == 当前分钟字符串；
  另有 4h -> sendGateTrainIntent、3h(非 fans) -> sendIndiaTrainIntent、
  15min -> sendSeatTrainIntent。放行条件 v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)，
  而 TrainUtils.init() 硬编码 FANS_SENDER_SET.add("12306")。

用法：python tools\_tmp_train_probe4.py [HH:MM]   （默认 12:40）
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from card_probe import card_area_texts, find_widget  # noqa: E402
from phone_ctl import Device  # noqa: E402
from scenario_birthday import Runner  # noqa: E402
from scenario_courier import ensure_write_sms, insert_sms  # noqa: E402

SERIAL = "ASALE3741B000022"
DAY = "2026-10-26"
MAIN_TEXT = ("【12306】莓兔冻购票成功，10月26日G3357次06车11C二等座，"
             "重庆北站18:40开往成都东站。铁警提示与详情: s.12306.cn/s/y/CFshrT")


def _log(msg: str) -> None:
    print(msg, flush=True)


def grab(d: Device, pattern: str) -> list[str]:
    out = d.shell(f"logcat -d | grep -E '{pattern}' | grep -v Athena | tail -200")
    return [ln for ln in out.splitlines() if ln.strip()]


def set_when(d: Device, hh: int, mm: int) -> None:
    import fast_clock

    ok = fast_clock.set_datetime(d, dt.date(2026, 10, 26), hh, mm, log=_log)
    _log(f"set_datetime({hh:02d}:{mm:02d}) -> {ok}  now={d.shell('date').strip()}")


def widget(d: Device) -> None:
    d.key(3)  # HOME
    time.sleep(1.5)
    nodes = d.dump()
    box = find_widget(nodes)
    texts = card_area_texts(nodes, box) if box else []
    _log(f"widget box={box} texts={texts}")


def main() -> None:
    hh, mm = (12, 40)
    if len(sys.argv) > 1:
        hh, mm = (int(x) for x in sys.argv[1].split(":"))
    d = Device(serial=SERIAL)
    r = Runner(d, _log)
    d.log = r.log
    if os.environ.get("TRAIN_SKIP_INSERT") != "1":
        _log("== 1) WRITE_SMS ==")
        ensure_write_sms(d, r)
        _log("== 2) 时间设到 12:25（发车前 6h 之前）==")
        set_when(d, 12, 25)
        d.shell("logcat -c")
        _log("== 3) 写 12306 短信 ==")
        insert_sms(d, r, sender="12306", body=MAIN_TEXT,
                   when=dt.datetime(2026, 10, 26, 12, 24), restricted=True)
        time.sleep(16)
        for ln in grab(d, "SmsExtract|SmsRegex|TrainUtils|TrainChina"):
            _log("   " + ln[:230])
    _log("== 4) 时间设到发车前 6 小时的整分 ==")
    set_when(d, hh, mm)
    d.shell("logcat -c")
    _log("   等 80 秒收集 TimeTick ...")
    time.sleep(80)
    hits = grab(d, "TrainUtils|TrainChinaUtils|TimeTick")
    if not hits:
        _log("   （没有 Train*/TimeTick 日志）")
    for ln in hits[-40:]:
        _log("   " + ln[:240])
    _log("== 5) 桌面小部件 ==")
    widget(d)


if __name__ == "__main__":
    main()
