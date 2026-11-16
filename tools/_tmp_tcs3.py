"""一次性：重新打开 CloudActivity，按 rid 点两个 TCS 更新按钮。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device

dev = Device()
dev.shell("am start -n com.example.tpk.client/.CloudActivity")
time.sleep(4)
print("focus:", dev.focus())
nodes = dev.dump()
print("节点数:", len(nodes))

for rid in ("btn_update_tcs_config", "btn_update_tcs_cloud_data"):
    matches = dev.find_all(nodes=nodes, rid=f"com.example.tpk.client:id/{rid}")
    if not matches:
        matches = dev.find_all(nodes=nodes, rid=rid)
    if not matches:
        print(f"{rid}: 没找到")
        continue
    node = matches[0]
    print(f"{rid}: center={node.center}")
    dev.tap_node(node)
    time.sleep(18 if "config" in rid else 28)

print("\nfocus after:", dev.focus())
