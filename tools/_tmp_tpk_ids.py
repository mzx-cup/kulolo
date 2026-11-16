"""一次性：列出所有 tpk 的 intentIds，找出 aitips 音乐/地图相关的。"""
from __future__ import annotations

import io
import json
import zipfile

APK = r"D:\代码\phone-remote\_tmp_core.apk"
z = zipfile.ZipFile(APK)
tpks = [n for n in z.namelist() if n.startswith("assets/prebuild_tpk/")]

rows = []
for name in tpks:
    raw = z.read(name)
    try:
        inner = zipfile.ZipFile(io.BytesIO(raw))
        cfg = inner.read("config.json").decode("utf-8", "replace")
        doc = json.loads(cfg)
    except Exception as exc:
        rows.append((name.rsplit("/", 1)[-1], f"<parse fail {exc}>"))
        continue
    ids = (doc.get("intent") or {}).get("intentIds") or []
    rows.append((name.rsplit("/", 1)[-1], ", ".join(ids)))

print(f"total {len(rows)}\n")
for base, ids in sorted(rows):
    if any(k in ids.upper() for k in ("AITIPS", "MUSIC", "VIDEO", "MAP", "COMMUTE")):
        print(f"{base:<62} {ids}")
