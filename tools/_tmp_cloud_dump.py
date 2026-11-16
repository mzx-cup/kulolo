"""一次性：dump CloudActivity 布局，核对按钮 rid/坐标。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device

dev = Device()
dev.shell("settings put system accelerometer_rotation 0")
dev.shell("settings put system user_rotation 0")
dev.shell("am start -n com.example.tpk.client/.CloudActivity")
time.sleep(3.5)
print("focus:", dev.focus())
print("size:", dev.screen_size())

nodes = dev.dump()
print(f"共 {len(nodes)} 节点")
for n in nodes:
    rid = n.rid or ""
    txt = n.text or ""
    if not (rid or txt):
        continue
    if any(k in rid for k in ("btn_", "et_", "switch_")) or txt:
        print(f"  rid={rid:<28} text={txt[:18]:<20} cls={n.cls.split('.')[-1]:<14} bounds={n.bounds}")
