"""一次性：为什么 10044 日志一行都没有 —— 查事件投递与国家码状态。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
print("device time:", dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip())
print("brain pid:", dev.shell("pidof com.transsion.atomicbrain").strip() or "(not running)")

dev.shell("logcat -c")
out = m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
print("dispatch:", out.strip()[:200])
time.sleep(6)
logs = m._read_rule_logs(dev)
print("TAB log lines:", len(logs.splitlines()))
for line in logs.splitlines()[:15]:
    print("  ", line.strip()[:200])
print("\n10044:", [l.strip()[:160] for l in logs.splitlines() if "10044" in l][:4])
print("country:", [l.strip()[:160] for l in logs.splitlines() if "getCountry" in l][:3])
