"""一次性：正确点击「更新TCSCONFIG」/「触发TCS更新云端数据」，看能否拉下 AITIPS_QQMUSIC 的 tpk。"""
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
time.sleep(3.5)
print("focus:", dev.focus(), "size:", dev.screen_size())

for rid, label, wait in (("btn_update_tcs_config", "更新TCSCONFIG", 20),
                         ("btn_update_tcs_cloud_data", "触发TCS更新云端数据", 30)):
    try:
        node = dev.wait_node(timeout=10, settle=0.6, rid=rid)
    except Exception as exc:
        print(f"{label}: 失败 {exc}")
        continue
    print(f"{label}: rid 命中 center={node.center} bounds={node.bounds}")
    dev.tap_node(node)
    time.sleep(wait)

print("\n=== TCS 云端日志 ===")
dev.shell("logcat -c")
time.sleep(2)
logs = dev.shell("logcat -d | grep -E 'TACS|TpkConfig|tpkConfig|downloadTpk|intentDefinition' | grep -v Athena | tail -40")
for l in logs.splitlines():
    print("  ", l.strip()[:200])
