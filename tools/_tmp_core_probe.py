"""一次性：在 atomiccore 里找 intentDefinition 的来源（assets / dex 常量）。"""
from __future__ import annotations

import re
import zipfile

APK = r"D:\代码\phone-remote\_tmp_core.apk"

z = zipfile.ZipFile(APK)
names = z.namelist()
print(f"entries: {len(names)}")

# 1) assets 里的 json/config
assets = [n for n in names if n.startswith("assets/")]
print(f"assets: {len(assets)}")
for n in assets[:80]:
    print("   ", n, z.getinfo(n).file_size)

# 2) 哪个文件里出现 AITIPS_QQMUSIC / AITIPS_XIMALAYA
print("\n=== 搜索字符串 ===")
for n in names:
    if z.getinfo(n).file_size > 60 * 1024 * 1024:
        continue
    if not n.endswith((".json", ".xml", ".txt", ".cfg", ".dex", ".bin")):
        continue
    data = z.read(n)
    for needle in (b"AITIPS_QQMUSIC", b"AITIPS_XIMALAYA", b"AITIPS_MUSIC_HEADSET"):
        if needle in data:
            print(f"   {n}: {needle.decode()}")
