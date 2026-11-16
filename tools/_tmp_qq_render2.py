"""一次性：规则 10044 命中后，看渲染链路有没有把卡推给小部件。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"

print("pm clear brain ...", dev.shell("pm clear com.transsion.atomicbrain").strip())
time.sleep(9)

dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
time.sleep(10)

logs = dev.shell("logcat -d | grep -v Athena")
print("matched:", any("sendIntent ruleId=10044" in l for l in logs.splitlines()))

print("\n=== 渲染链路 ===")
for l in logs.splitlines():
    if any(k in l for k in ("TpkWidgetServiceCardProvider", "SuggestionServiceCardManager",
                            "SuggestionWidgetHostViewV2", "AtomicServiceCard",
                            "ServiceCardStateManager", "QQMUSIC", "qqmusic")):
        low = l.lower()
        if "phenotype" in low or "appmodifer" in low:
            continue
        print("  ", l.strip()[:230])

print("\n=== 当前小部件 ===")
dev.key(3)
time.sleep(3)
nodes = dev.dump()
w = card_probe.find_widget(nodes)
print("widget:", w)
box = card_probe.card_box(nodes, w) if w else None
print("box:", box, "texts:", card_probe.card_area_texts(nodes, box) if box else [])
