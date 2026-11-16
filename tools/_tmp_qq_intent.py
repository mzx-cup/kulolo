"""一次性：看 10044 的 intent 名、以及云端 widget 服务表里有没有 QQ 音乐。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(7)

raw = dev.shell("logcat -d | grep -v Athena | tail -600")
print("=== intent / 10044 相关 ===")
for line in raw.splitlines():
    if "10044" in line or "QQMUSIC" in line or "qqmusic" in line.lower() and "Widget" in line:
        print(line.strip()[:260])

print("\n=== 已注册的 widget service 组件（云端表）===")
svc = dev.shell("cmd package query-services --brief 2>/dev/null | head -40")
print(svc[:1200])

print("\n=== 所有 2x2 widget provider ===")
prov = dev.shell("dumpsys appwidget 2>/dev/null | grep -i provider | head -30")
print(prov[:1500])
