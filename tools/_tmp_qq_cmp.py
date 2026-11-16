"""一次性：对比「能出卡」与「不出卡」两条链路在 TACS/Tpk 渲染日志上的差异。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()

KEYS = ("TACS-ServiceDispatchManager", "TpkWidgetServiceCardProvider",
        "ServiceCardStateManager", "SuggestionServiceCardManager")

for pkg, label in (("com.ximalaya.ting.android", "喜马拉雅（能出卡）"),
                   ("com.tencent.qqmusic", "QQ音乐（不出卡）")):
    print(f"\n{'='*20} {label} {'='*20}")
    dev.shell("pm clear com.transsion.atomicbrain >/dev/null")
    time.sleep(9)
    dev.shell("logcat -c")
    m._dispatch(dev, "AppSuggestEvent", {"app_list": [pkg]})
    time.sleep(9)
    logs = dev.shell("logcat -d | grep -v Athena")
    hit = [l for l in logs.splitlines() if "sendIntent" in l and "ruleId" in l]
    print("命中规则:", hit[-1].strip()[:120] if hit else "无")
    for l in logs.splitlines():
        if any(k in l for k in KEYS):
            s = l.strip()
            if "saveCardStateData" in s or "getMaxTopExposure" in s or "getMaxExistDuration" in s:
                continue
            print("  ", s[:200])
