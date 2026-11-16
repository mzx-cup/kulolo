"""一次性：看 ability 19 AppUsagePeriod 到底要什么，并试规则 10044（习惯分支）。"""
from __future__ import annotations

import re
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"


def probe(data_type: str, payload: dict, rules: tuple[str, ...]) -> str:
    dev.shell("logcat -c")
    m._dispatch(dev, data_type, payload)
    time.sleep(5)
    logs = m._read_rule_logs(dev)
    print(f"--- {data_type} ---")
    for line in logs.splitlines():
        if "AppUsagePeriod" in line or "AppUsageTime" in line:
            print("  ", line.strip()[:230])
    for rid in rules:
        hit = [l.split("TAB.")[-1][:200] for l in logs.splitlines()
               if f"ruleId={rid}" in l and ("not match" in l or "AND match" in l)]
        print(f"  rule {rid}: {hit}")
    return logs


print("=== A) HEADSET_PLUG → 10023 ===")
probe("HEADSET_PLUG", {"state": 1, "type": 1}, ("10023",))

print("\n=== B) AppSuggestEvent → 10044（习惯分支，不用耳机）===")
probe("AppSuggestEvent", {"app_list": [PKG]}, ("10044", "10023"))
