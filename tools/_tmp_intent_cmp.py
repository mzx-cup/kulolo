"""一次性：对比两个 intent 在 TACS 里是否通过 intentDefinition 过滤。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()

for pkg, label in (("com.ximalaya.ting.android", "XIMALAYA"),
                   ("com.tencent.qqmusic", "QQMUSIC")):
    dev.shell("pm clear com.transsion.atomicbrain >/dev/null")
    time.sleep(9)
    dev.shell("logcat -c")
    m._dispatch(dev, "AppSuggestEvent", {"app_list": [pkg]})
    time.sleep(9)
    logs = dev.shell("logcat -d | grep -v Athena")
    print(f"\n===== {label} =====")
    for l in logs.splitlines():
        if any(k in l for k in ("sendIntent:intentId", "intentDefinition",
                                "handleTpkIntent", "dispatchServices availableIntentInfoToDispatch",
                                "no needCheckActions")):
            print("  ", l.strip()[:220])
