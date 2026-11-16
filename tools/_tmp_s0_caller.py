"""找 s0 的调用者 + checkTrain 遍历 TRAIN_SET 时的 per-trip 过滤门。"""
import sys, logging, re
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg; _lg.remove()
except Exception: pass
from androguard.core.dex import DEX
d = DEX(open(r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex","rb").read())
CLS = "Lcom/transsion/atomicbrain/data/train/f;"
# 1) 谁调 s0 / k / j
print("=== callers of s0 / k / j (train/f) ===")
for c in d.get_classes():
    for m in c.get_methods():
        code = m.get_code()
        if not code: continue
        try: bc = code.get_bc()
        except Exception: continue
        for ins in bc.get_instructions():
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            if "train/f;" in out and "invoke" in ins.get_name() and re.search(r"->(s0|k|j)\(", out):
                print(f"  {c.get_name()}->{m.get_name()}: {ins.get_name()} {out[:100]}")

# 2) dump k()（checkTrainOnWorker）关键行：看 per-trip 过滤
print("\n===== k() 关键行 =====")
for c in d.get_classes():
    if str(c.get_name()) != CLS: continue
    for m in c.get_methods():
        if m.get_name() != "k": continue
        bc = m.get_code().get_bc()
        for i, ins in enumerate(bc.get_instructions()):
            out = ins.get_output() if hasattr(ins,"get_output") else ""
            nm = ins.get_name()
            if any(x in nm for x in ("invoke","const-string","if-","goto")):
                print(f"  {i:3} {nm:20} {out[:100]}")
