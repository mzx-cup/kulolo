"""Probe: insert a 12306 train SMS and watch how atomicbrain parses it."""
from __future__ import annotations

import datetime as dt
import sys
import time

import fast_clock
from phone_ctl import Device
from scenario_courier import _shq, _run, ensure_write_sms, insert_sms
from scenario_birthday import Runner

SERIAL = "ASALE3741B000022"
BODY = ("【12306】莓兔冻购票成功，10月25日G3357次06车11C二等座，"
        "重庆北站18:40开往成都东站。铁警提示与详情: s.12306.cn/s/y/CFshrT")

d = Device(serial=SERIAL)


def emit(e):
    kind = e.get("kind") or e.get("type") or "?"
    msg = e.get("text") or e.get("msg") or e.get("title") or ""
    left = e.get("remain")
    if left:
        print(f"[{kind}] {msg} ({left}s)")
    else:
        print(f"[{kind}] {msg}")


r = Runner(d, emit)
d.log = r.log

ensure_write_sms(d, r)

# 1) set device time to the train date, 4 hours before departure
target = dt.date(2026, 10, 25)
print("set time ->", target, "14:00")
ok = fast_clock.set_datetime(d, target, 14, 0, log=print)
print("fast_clock ok:", ok)
print("device date:", d.shell("date").strip())

# 2) insert SMS dated now
d.shell("logcat -c")
when = dt.datetime(target.year, target.month, target.day, 14, 0)
print("insert sms...")
try:
    got = insert_sms(d, r, sender="12306", body=BODY, when=when, restricted=True)
    print("insert ok:", got.splitlines()[0][:120] if got else "")
except Exception as exc:
    print("insert failed:", exc)

time.sleep(3)

# 3) dump brain logs about sms / train
out = d.shell("logcat -d | grep -iE 'SmsDataPercept|Train|12306|trainreminder' | grep -v adbd | tail -40")
print("---- logs ----")
print(out or "(none)")

# 4) move time to departure - 3h
print("set time -> 15:40")
fast_clock.set_datetime(d, target, 15, 40, log=print)
d.key(3)  # HOME
time.sleep(2)
out2 = d.shell("logcat -d | grep -iE 'Train|trainreminder|AITIPS_Train' | grep -v adbd | tail -20")
print("---- logs after time jump ----")
print(out2 or "(none)")
