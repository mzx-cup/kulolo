"""在新版 brain dex 里列出某个包前缀下所有类与方法概览。

用法: python tools\_tmp_fan_cls.py <包前缀>
"""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
prefix = sys.argv[1] if len(sys.argv) > 1 else "data/flight"

d = DEX(open(DEX_PATH, "rb").read())
for c in sorted(d.get_classes(), key=lambda x: x.get_name()):
    name = c.get_name()
    if prefix not in name:
        continue
    methods = []
    for m in c.get_methods():
        code = m.get_code()
        sz = code.get_length() if code else 0
        methods.append(f"{m.get_name()}{m.get_descriptor()}[{sz}]")
    print(f"\n{name}")
    for i in range(0, len(methods), 3):
        print("   " + "  ".join(methods[i:i+3]))
