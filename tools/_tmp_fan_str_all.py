"""按 const-string 关键词在全 dex 中定位方法（不限包）。

用法: python tools\_tmp_fan_str_all.py <关键词...>
"""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
KEYWORDS = sys.argv[1:] or ["seed"]

d = DEX(open(DEX_PATH, "rb").read())
for c in d.get_classes():
    cname = c.get_name()
    for m in c.get_methods():
        code = m.get_code()
        if code is None:
            continue
        found = []
        for ins in code.get_bc().get_instructions():
            if "const-string" in ins.get_name():
                val = ins.get_output()
                for kw in KEYWORDS:
                    if kw in val:
                        found.append(val.strip())
                        break
        if found:
            print(f"\n{cname} -> {m.get_name()}{m.get_descriptor()}")
            for v in found:
                print("   ", v[:200])
