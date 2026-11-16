"""一次性：直接从 brain APK 读规则 JSON，映射 rule_id -> intent_id。"""
from __future__ import annotations

import json
import zipfile

APK = r"D:\代码\phone-remote\_tmp_brain.apk"
z = zipfile.ZipFile(APK)
rules = [n for n in z.namelist() if n.startswith("assets/rule/")]

for name in sorted(rules):
    doc = json.loads(z.read(name).decode("utf-8", "replace"))
    rid = str(doc.get("rule_id", "?"))
    if rid in {"10023", "10044", "10043", "10042", "10102", "10056", "10057"}:
        print(f"{rid:<8} {doc.get('intent_id'):<58} {name.rsplit('/', 1)[-1]:<42} {doc.get('rule_name')}")

print("\n=== 所有 aitips 音乐/视频/地图 intent ===")
for name in sorted(rules):
    doc = json.loads(z.read(name).decode("utf-8", "replace"))
    iid = doc.get("intent_id") or ""
    if any(k in iid.upper() for k in ("MUSIC", "VIDEO", "QQ", "MAP", "AMAP", "COMMUTE", "XIMALAYA")):
        print(f"{str(doc.get('rule_id')):<8} {iid:<58} {name.rsplit('/', 1)[-1]}")
