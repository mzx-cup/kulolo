"""dump train/g;->a(J,J) 与 b(J,J)：主卡/接驳卡的时间窗判定。"""
import sys, logging
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg; _lg.remove()
except Exception: pass
from androguard.core.dex import DEX
d = DEX(open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex","rb").read())
CLS = "Lcom/transsion/atomicbrain/data/train/g;"
for c in d.get_classes():
    if str(c.get_name()) != CLS: continue
    for m in c.get_methods():
        code = m.get_code()
        if not code: continue
        bc = code.get_bc()
        print(f"\n===== g->{m.get_name()}() =====")
        for i, ins in enumerate(bc.get_instructions()):
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            print(f"  {i:3} {ins.get_name():22} {out[:110]}")
