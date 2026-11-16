"""1) dump X(transferRide) 全部指令看时间门；2) 找谁调 X（caller）。"""
import sys, logging, re
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg; _lg.remove()
except Exception: pass
from androguard.core.dex import DEX
d = DEX(open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex","rb").read())

TARGET_CLS = "Lcom/transsion/atomicbrain/data/train/f;"
TARGET_M = "X"

# 1) dump X 全指令
for c in d.get_classes():
    if str(c.get_name()) != TARGET_CLS: continue
    for m in c.get_methods():
        if m.get_name() != TARGET_M: continue
        code = m.get_code(); bc = code.get_bc()
        print(f"=== {c.get_name()}->{m.get_name()}  registers={code.get_registers_size()}")
        for i, ins in enumerate(bc.get_instructions()):
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            print(f"  {i:3} {ins.get_name():22} {out[:120]}")

# 2) caller：谁 invoke-super/virtual X 或 invoke 里带 train/f;->X
print("\n=== callers of train/f;->X ===")
for c in d.get_classes():
    for m in c.get_methods():
        code = m.get_code()
        if not code: continue
        try: bc = code.get_bc()
        except Exception: continue
        for ins in bc.get_instructions():
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            if "train/f;" in out and "->X" in out and "invoke" in ins.get_name():
                print(f"  {c.get_name()}->{m.get_name()}: {ins.get_name()} {out[:110]}")
