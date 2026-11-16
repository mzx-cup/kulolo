"""Dump smali of a method found by substring on class + method.

用法: python tools\_tmp_fan_dump2.py <class_sub> <method_name> [full_descriptor_substring]
"""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
cls_sub = sys.argv[1]
m_name = sys.argv[2] if len(sys.argv) > 2 else None

d = DEX(open(DEX_PATH, "rb").read())
for c in d.get_classes():
    if cls_sub not in c.get_name():
        continue
    for m in c.get_methods():
        if m_name and m.get_name() != m_name:
            continue
        code = m.get_code()
        if code is None:
            continue
        print(f"\n===== {c.get_name()} -> {m.get_name()}{m.get_descriptor()} =====")
        for ins in code.get_bc().get_instructions():
            print(f"{ins.get_name():<20} {ins.get_output()}")
