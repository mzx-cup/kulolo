"""一次性：抓桌面智慧建议小部件每一屏的文案 + 截图，确认 QQ 音乐卡长什么样。"""
from __future__ import annotations

import sys

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device

dev = Device()
dev.key(3)          # HOME
import time

time.sleep(1.5)

nodes = dev.dump()
widget = card_probe.find_widget(nodes)
print("widget box:", widget)
box = card_probe.card_box(nodes, widget)
print("card box:", box)
print("current screen texts:", card_probe.card_area_texts(nodes, box))
print()
for n in nodes:
    if n.rid and n.rid.startswith("atomic"):
        print(f"  {n.rid}: {n.text!r} {n.desc!r} {n.bounds}")
