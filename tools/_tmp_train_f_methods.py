"""Dump TrainChinaUtils (obfuscated as data/train/f) key methods from new brain dex."""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
data = open(DEX_PATH, "rb").read()
d = DEX(data)

target_cls = None
for c in d.get_classes():
    if "data/train/f;" in c.get_name():
        target_cls = c
        break

if not target_cls:
    print("class not found")
    sys.exit(1)

print("class:", target_cls.get_name())
for m in target_cls.get_methods():
    code = m.get_code()
    if code is None:
        continue
    print(f"  {m.get_name()}{m.get_descriptor()}  ({code.get_length()} bytes)")
