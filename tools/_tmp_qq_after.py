"""一次性：命中 10044 后立刻看渲染链路 + 小部件每一屏的文案。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
import scenario_life_card as m

dev = Device()

print("=== 发事件前，先看当前小部件 ===")
dev.key(3)
time.sleep(1.2)
nodes = dev.dump()
w = card_probe.find_widget(nodes)
box = card_probe.card_box(nodes, w)
print("box:", box, "texts:", card_probe.card_area_texts(nodes, box))

dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(7)

logs = dev.shell("logcat -d")
print("\n=== 规则判定 ===")
for line in logs.splitlines():
    if "10044" in line:
        print(" ", line.strip()[:200])

print("\n=== 渲染链路（TpkWidgetServiceCardProvider / SuggestionServiceCardManager）===")
for line in logs.splitlines():
    if ("TpkWidgetServiceCardProvider" in line
            or "SuggestionServiceCardManager:  top" in line
            or "SuggestionWidgetHostViewV2: updateViews" in line
            or "AtomicServiceCard:  getMaxTopExposureDuration" in line):
        print(" ", line.strip()[:240])

time.sleep(2)
dev.key(3)
time.sleep(1.2)
nodes = dev.dump()
w = card_probe.find_widget(nodes)
box = card_probe.card_box(nodes, w)
print("\n=== 发事件后小部件 ===")
print("box:", box, "texts:", card_probe.card_area_texts(nodes, box))
for n in nodes:
    if n.rid and (n.rid.startswith("atomic") or "widget" in n.rid.lower()):
        print(f"  {n.rid}: {n.text!r} {n.bounds}")
