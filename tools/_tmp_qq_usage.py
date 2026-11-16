"""一次性：查 QQ 音乐当前的 usage 统计（brain 视角 + dumpsys 视角）。"""
from __future__ import annotations

import re
import sys

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

PKG = "com.tencent.qqmusic"

dev = Device()

print("=== pm path ===")
print(dev.shell(f"pm path {PKG}").strip() or "(not installed)")

print("\n=== dumpsys usagestats ===")
raw = dev.shell("dumpsys usagestats -c")
for line in raw.splitlines():
    if PKG in line:
        print(line.strip()[:300])

print("\n=== brain usage probe ===")
probe = m._fire_probe(dev, PKG, "10023", settle=5)
print("matched:", probe.get("matched"))
print("blocked:", probe.get("blocked"))
print("usage:", probe.get("usage"))
print("country:", probe.get("country"))
print("dispatch_ok:", probe.get("dispatch_ok"))
