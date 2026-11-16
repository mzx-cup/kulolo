"""一次性：验证 HEADSET_PLUG 事件能否触发 QQ 音乐规则 10023。"""
from __future__ import annotations

import re
import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"
RULE = "10023"


def fire(data_type: str, payload: dict | None) -> dict:
    dev.shell("logcat -c")
    out = m._dispatch(dev, data_type, payload)
    time.sleep(5)
    logs = m._read_rule_logs(dev)
    usage = None
    for mm in re.finditer(r"AppUsageTimeAbility: isAbilityMatch:usage=(\d+)", logs):
        usage = int(mm.group(1))
    blocked = None
    for mm in re.finditer(r"not match:sb=([\d,]*)\s+ruleId=(\d+)", logs):
        if mm.group(2) == RULE:
            ids = [x for x in mm.group(1).split(",") if x]
            blocked = ids[-1] if ids else None
    matched = bool(re.search(rf"isRuleMatch AND match:sb=[\d,]*\s+ruleId={RULE}\b", logs)) or bool(
        re.search(rf"sendIntent ruleId={RULE}\b", logs))
    return {"out": out.strip()[:200], "usage": usage, "blocked": blocked,
            "matched": matched, "logs": logs}


print("=== 1) AppSuggestEvent ===")
a = fire("AppSuggestEvent", {"app_list": [PKG]})
print("dispatch:", a["out"])
print("usage:", a["usage"], "blocked:", a["blocked"], "matched:", a["matched"])
print("rule lines:", [l for l in a["logs"].splitlines() if RULE in l][:6])

print("\n=== 2) HEADSET_PLUG state=1 type=1 ===")
b = fire("HEADSET_PLUG", {"state": 1, "type": 1})
print("dispatch:", b["out"])
print("usage:", b["usage"], "blocked:", b["blocked"], "matched:", b["matched"])
print("rule lines:", [l for l in b["logs"].splitlines() if RULE in l][:6])
print("\nability18 lines:", [l for l in b["logs"].splitlines() if "Headset" in l or "18" in l][:6])
