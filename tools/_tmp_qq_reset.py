"""一次性：清 brain 数据看 DayCount 是否归零、usage 是否保留。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"

print("清之前：")
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
time.sleep(5)
logs = dev.shell("logcat -d | grep -v Athena")
for kw in ("DayCountAbility", "AppUsageTimeAbility: isAbilityMatch:usage"):
    for line in logs.splitlines():
        if kw in line:
            print("  ", line.strip()[:180])

print("\nclean brain/atomiccore/launcher ...")
for pkg in ("com.transsion.atomicbrain", "com.transsion.atomiccore",
            "com.transsion.launcher3"):
    print("  ", dev.shell(f"pm clear {pkg}").strip()[:60])
time.sleep(8)

print("\n清之后：")
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
time.sleep(6)
logs = dev.shell("logcat -d | grep -v Athena")
for kw in ("DayCountAbility", "AppUsageTimeAbility: isAbilityMatch:usage",
           "getCountry", "ruleId=10044"):
    for line in logs.splitlines():
        if kw in line:
            print("  ", line.strip()[:200])
