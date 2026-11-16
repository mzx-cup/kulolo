"""一次性：解析 prebuild_tpk，找出每个 tpk 服务的 intentId。"""
from __future__ import annotations

import io
import json
import zipfile

APK = r"D:\代码\phone-remote\_tmp_core.apk"
z = zipfile.ZipFile(APK)
tpks = [n for n in z.namelist() if n.startswith("assets/prebuild_tpk/")]
print(f"tpk: {len(tpks)}")

WANT = ("QQMUSIC", "XIMALAYA", "MUSIC", "VIDEO", "COMMUTE", "MAP", "_AMAP")


def dump_tpk(name: str) -> list[str]:
    raw = z.read(name)
    try:
        inner = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        return [f"<not zip, {len(raw)}B>"]
    out = []
    for n in inner.namelist():
        data = inner.read(n)
        for tag in (b"intentId", b"intent_id", b"AITIPS_"):
            idx = data.find(tag)
            if idx >= 0:
                seg = data[max(0, idx - 60): idx + 260]
                out.append(f"{n}: {seg[:300]!r}")
                break
    return out


for name in tpks:
    base = name.rsplit("/", 1)[-1]
    if not any(w.lower() in base.lower() for w in WANT):
        continue
    print(f"\n### {base} ({z.getinfo(name).file_size}B)")
    for line in dump_tpk(name)[:6]:
        print("   ", line[:280])
