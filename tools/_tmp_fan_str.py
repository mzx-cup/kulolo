"""在新版 brain dex 里按日志字符串定位混淆后的方法。

用法: python tools\_tmp_fan_str.py <关键词...>
"""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
KEYWORDS = sys.argv[1:] or ["checkTrain"]

d = DEX(open(DEX_PATH, "rb").read())

hits = {}
for c in d.get_classes():
    cname = c.get_name()
    if not any(k in cname for k in ("train", "flight", "Flight")):
        continue
    for m in c.get_methods():
        code = m.get_code()
        if code is None:
            continue
        found = []
        for ins in code.get_bc().get_instructions():
            name = ins.get_name()
            if "const-string" in name:
                val = ins.get_output()
                for kw in KEYWORDS:
                    if kw in val:
                        found.append(val.strip())
                        break
        if found:
            hits[(cname, m.get_name(), m.get_descriptor())] = found

for (cls, mn, md), vals in hits.items():
    print(f"\n{cls} -> {mn}{md}")
    for v in vals:
        print("   ", v[:160])
