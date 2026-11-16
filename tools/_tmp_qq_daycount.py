"""一次性：看 10044 卡在 22（DayCount）时 count 到底是多少。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(6)

logs = dev.shell("logcat -d | grep -v Athena")
for kw in ("DayCount", "count", "CardShowing", "MaxCount", "recordRuleCount"):
    print(f"--- {kw} ---")
    for line in logs.splitlines():
        if kw in line:
            print("  ", line.strip()[:220])
    print()
