"""dump s0（X 的调用者）与 O（返回 trip json 的门）方法体。"""
import sys, logging
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg; _lg.remove()
except Exception: pass
from androguard.core.dex import DEX
d = DEX(open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex","rb").read())
CLS = "Lcom/transsion/atomicbrain/data/train/f;"
want = {"s0", "O", "F", "q0"}
for c in d.get_classes():
    if str(c.get_name()) != CLS: continue
    for m in c.get_methods():
        if m.get_name() not in want: continue
        code = m.get_code(); bc = code.get_bc()
        print(f"\n===== {m.get_name()}()  regs={code.get_registers_size()} =====")
        for i, ins in enumerate(bc.get_instructions()):
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            nm = ins.get_name()
            line = f"  {i:3} {nm:22} {out[:110]}"
            # s0 只打关键行（invoke/const-string/cond）
            if m.get_name() == "s0":
                if any(k in nm for k in ("invoke","const-string","if-","goto","cmp")) or "train" in out or "X(" in out:
                    print(line)
            else:
                print(line)
