"""dump TrainChinaUtils.enforceDisplayWindows 的窗口判定（Lcom/transsion/atomicbrain/data/train/f;）。"""
import logging
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg; _lg.remove()
except Exception: pass
from androguard.core.dex import DEX
d = DEX(open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex","rb").read())
CLS = "Lcom/transsion/atomicbrain/data/train/f;"
# 找 enforceDisplayWindows 相关方法（按 const-string 定位）
for c in d.get_classes():
    if str(c.get_name()) != CLS: continue
    for m in c.get_methods():
        code = m.get_code()
        if not code: continue
        bc = code.get_bc()
        outs = []
        for ins in bc.get_instructions():
            o = ins.get_output() if hasattr(ins,"get_output") else ""
            outs.append((ins.get_name(), o))
        joined = " ".join(o for _,o in outs)
        if "enforceDisplayWindows" in joined or "outside window" in joined or "transfer outside" in joined:
            print(f"\n===== {m.get_name()} =====")
            for i,(nm,o) in enumerate(outs):
                if any(x in nm for x in ("const","invoke","if-","goto","cmp")):
                    print(f"  {i:3} {nm:18} {o[:110]}")
