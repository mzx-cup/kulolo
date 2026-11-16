"""dump train/g.a 与 g.b 的精确时间窗判定（arg 顺序 + 边界）。"""
import logging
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
        if m.get_name() not in ("a","b"): continue
        code = m.get_code()
        if not code: continue
        print(f"\n===== g;->{m.get_name()} =====")
        bc = code.get_bc()
        for i, ins in enumerate(bc.get_instructions()):
            nm = ins.get_name()
            o = ins.get_output() if hasattr(ins,"get_output") else ""
            print(f"  {i:3} {nm:20} {o[:90]}")
