"""一次性：规则 intent -> 是否有对应 tpk 渲染服务，交叉核对。"""
from __future__ import annotations

import io
import json
import zipfile

rules = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_brain.apk")
core = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_core.apk")

rmap: dict[str, list[str]] = {}
for n in rules.namelist():
    if n.startswith("assets/rule/") and n.endswith(".json"):
        d = json.loads(rules.read(n).decode("utf-8", "replace"))
        iid = d.get("intent_id")
        if iid:
            rmap.setdefault(iid, []).append(
                f"{d.get('rule_id')}:{n.rsplit('/', 1)[-1]}")

have: dict[str, str] = {}
for n in core.namelist():
    if not (n.startswith("assets/prebuild_tpk/") and n.endswith(".tpk")):
        continue
    try:
        inner = zipfile.ZipFile(io.BytesIO(core.read(n)))
        cfg = json.loads(inner.read("config.json").decode("utf-8", "replace"))
    except Exception:
        continue
    for iid in ((cfg.get("intent") or {}).get("intentIds") or []):
        have[iid] = n.rsplit("/", 1)[-1]

TARGETS = [
    "transsion.intent.aitips.AITIPS_QQMUSIC",
    "transsion.intent.aitips.AITIPS_Music_Recent",
    "transsion.intent.aitips.AITIPS_Commute_Widget_Amap",
    "transsion.intent.aitips.AITIPS_Ximalaya_Audiobook_Widget",
    "transsion.intent.aitips.AITIPS_video_Recent",
]

for iid in TARGETS:
    short = iid.rsplit(".", 1)[-1]
    tpk = f"有 → {have[iid]}" if iid in have else "★ 缺失（没有渲染服务）"
    print(f"{short:<34} {tpk}")
    print(f"{'':<34} 规则 → {', '.join(rmap.get(iid, [])) or '无'}")
    print()
