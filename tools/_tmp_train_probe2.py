"""Probe 2: after an SMS was parsed, what does brain do about the train card?"""
from __future__ import annotations

import datetime as dt
import sys
import time

import card_probe
import fast_clock
from phone_ctl import Device

SERIAL = "ASALE3741B000022"
d = Device(serial=SERIAL)

target = dt.date(2026, 10, 25)

if len(sys.argv) > 1:
    hh, mm = (int(x) for x in sys.argv[1].split(":"))
    print("set time ->", target, f"{hh:02d}:{mm:02d}")
    fast_clock.set_datetime(d, target, hh, mm, log=print)
    time.sleep(2)

d.key(3)
time.sleep(2)

print("device date:", d.shell("date").strip())
print("focus:", d.focus())

out = d.shell(
    "logcat -d | grep -iE 'Train|trainreminder|590001|AITIPS_Train' "
    "| grep -v adbd | grep -v hwcomposer | tail -30")
print("---- train logs ----")
print(out or "(none)")

nodes = d.dump()
w = card_probe.find_widget(nodes)
print("widget box:", w)
if w:
    print("texts:", card_probe.card_area_texts(nodes, w))
else:
    print("no widget found")
