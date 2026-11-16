"""一次性：更新 TCS 配置/云端数据后，看 AITIPS_QQMUSIC 能不能拿到 tpkConfig。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
CLOUD = "com.example.tpk.client/.CloudActivity"

dev.shell("settings put system accelerometer_rotation 0")
dev.shell("settings put system user_rotation 0")
dev.shell(f"am start -n {CLOUD}")
time.sleep(3)

for rid, label, wait in (("btn_update_tcs_config", "更新TCSCONFIG", 18),
                         ("btn_update_tcs_cloud_data", "触发TCS更新云端数据", 25)):
    node = dev.wait_nodes(timeout=8, settle=0.6, rid=rid)
    if not node:
        print(f"{label}: 没找到 {rid}")
        continue
    print(f"{label}: tap {node[0].center}")
    dev.tap_node(node[0])
    time.sleep(wait)

dev.key(3)
time.sleep(1)
dev.shell("pm clear com.transsion.atomicbrain >/dev/null")
time.sleep(9)

dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(9)
logs = dev.shell("logcat -d | grep -v Athena")
for l in logs.splitlines():
    if "AITIPS_QQMUSIC" in l or "QQMUSIC" in l:
        print("  ", l.strip()[:230])
hit = [l for l in logs.splitlines() if "sendIntent" in l]
print("sendIntent:", hit[-1].strip()[:120] if hit else "无")
