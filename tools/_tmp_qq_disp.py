"""一次性：确认 dispatch 是否成功 + 10043/10044 判定 + intent priority 表。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
print("brain pid:", dev.shell("pidof com.transsion.atomicbrain").strip())

dev.shell("logcat -c")
out = m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
print("dispatch out:", out.strip()[:300])
time.sleep(8)

logs = dev.shell("logcat -d | grep -v Athena")
print("\n=== AppSuggestEvent ===")
for l in logs.splitlines():
    if "AppSuggestEvent" in l or "handleListenerData" in l:
        print("  ", l.strip()[:180])
print("\n=== 10043/10044 ===")
for l in logs.splitlines():
    if ("10043" in l or "10044" in l):
        print("  ", l.strip()[:190])
print("\n=== intent priority ===")
for l in logs.splitlines():
    if "IntentPriority" in l or "AITIPS_QQMUSIC" in l:
        print("  ", l.strip()[:190])
