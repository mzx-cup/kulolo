"""一次性：推到很远的日期绕开 DayCount(22)，命中 10044 后逐屏 dump+截图。"""
from __future__ import annotations

import sys
import time
from datetime import date, timedelta

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
from scenario_birthday import Runner, set_system_datetime
import scenario_life_card as m

dev = Device()
r = Runner(dev, lambda e: None)
dev.log = r.log
PKG = "com.tencent.qqmusic"


def fire() -> tuple[bool, str]:
    dev.shell("logcat -c")
    m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
    time.sleep(6)
    logs = m._read_rule_logs(dev)
    lines = [l.strip() for l in logs.splitlines() if "10044" in l]
    ok = any("AND match" in l for l in lines)
    fail = [l for l in lines if "not match" in l]
    return ok, (fail[0][:170] if fail else "(no verdict)")


today = date(*map(int, dev.shell("date '+%Y-%m-%d'").strip().split("-")))
for delta in (5, 10, 20, 30):
    day = today + timedelta(days=delta)
    set_system_datetime(dev, r, day, 12, 0)
    ok, why = fire()
    print(f"{day}: matched={ok} {why}")
    if ok:
        break
else:
    sys.exit("一直卡着，放弃")

dev.key(3)
time.sleep(2)

print("\n=== 逐屏 ===")
for page in range(1, 7):
    nodes = dev.dump()
    w = card_probe.find_widget(nodes)
    box = card_probe.card_box(nodes, w)
    texts = card_probe.card_area_texts(nodes, box)
    print(f"第 {page} 屏: {texts}")
    if texts:
        shot = card_probe.save_shot(dev, r"D:\代码\phone-remote", f"_tmp_qqp{page}")
        print(f"   截图 {shot}")
    if box:
        y = (box[1] + box[3]) // 2
        dev.swipe((box[2] - 80, y), (box[0] + 80, y), ms=280)
        time.sleep(1.6)
