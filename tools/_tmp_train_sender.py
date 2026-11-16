"""验证：非 FANS ROM 下，发件人不是 12306 时 saveTrainData 会不会放行。

smali（TrainUtils.saveTrainData(Map)，地址按 code unit）：
    68  sget-boolean  v8, IS_FANS_ROM
    70  if-nez       v8, +16        ; IS_FANS_ROM 真 -> 86（继续处理）
    72  FANS_SENDER_SET.contains(senderId) -> v8
    78  if-eqz       v8, +8        ; 不在集合里 -> 86（继续处理）；在集合里 -> 落空
    80  const-string "saveTrainData:not fans rom,but 12306 train."
    82  TABLog.i
    85  return-void                ; 只有「非 FANS + 发件人=12306」才丢弃
    86  ...（继续：查重、写 TRAIN_SET、写 MMKV）

所以把发件人从 12306 换成别的号码，非 FANS ROM 也应当入库。
入库后 checkTrain 的 v13=false，走 depart-3h 的 sendIndiaTrainIntent 分支。

用法：python tools\\_tmp_train_sender.py [sender] [HH:MM]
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
BODY = ("【12306】莓兔冻购票成功，10月26日G3357次06车11C二等座，"
        "重庆北站18:40开往成都东站。铁警提示与详情: s.12306.cn/s/y/CFshrT")


def _log(msg: str) -> None:
    print(msg, flush=True)


def grab(d: Device, pattern: str) -> list[str]:
    out = d.shell(f"logcat -d | grep -E '{pattern}' | grep -v adbd | tail -120")
    return [ln for ln in out.splitlines() if ln.strip()]


def main() -> None:
    sender = sys.argv[1] if len(sys.argv) > 1 else "10690300"
    hh, mm = (15, 40)
    if len(sys.argv) > 2:
        hh, mm = (int(x) for x in sys.argv[2].split(":"))
    d = Device(serial=SERIAL)
    r = Runner(d, _log)
    d.log = r.log
    _log(f"== sender={sender} ==")
    ensure_write_sms(d, r)
    import fast_clock

    _log(f"set 12:25 -> {fast_clock.set_datetime(d, dt.date(2026, 10, 26), 12, 25, log=_log)}")
    d.shell("logcat -c")
    insert_sms(d, r, sender=sender, body=BODY,
               when=dt.datetime(2026, 10, 26, 12, 24), restricted=True)
    time.sleep(12)
    for ln in grab(d, "SmsRegex|TrainUtils|SmsDataPercept"):
        _log("   " + ln[:240])
    _log(f"== 跳到发车前 3 小时 {hh:02d}:{mm:02d} ==")
    _log(f"set -> {fast_clock.set_datetime(d, dt.date(2026, 10, 26), hh, mm, log=_log)}")
    d.shell("logcat -c")
    time.sleep(80)
    hits = grab(d, "TrainUtils|TrainChinaUtils|indiatip|indiaTrainTip|checkTrain|TrainChinaCard")
    if not hits:
        _log("   （没有 Train* 日志）")
    for ln in hits[-30:]:
        _log("   " + ln[:240])
    d.key(3)
    time.sleep(1.5)
    nodes = d.dump()
    box = find_widget(nodes)
    _log(f"widget box={box} texts={card_area_texts(nodes, box) if box else []}")
    _log("train intent 相关：")
    for ln in grab(d, "AITIPS_Train|Train_Reminder|sendNormalTrainIntent|sendIndiaTrainIntent"):
        _log("   " + ln[:240])


if __name__ == "__main__":
    main()
