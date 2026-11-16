"""定位 transferRide/didi 门逻辑（修：用 EncodedMethod + 静音 loguru）。"""
import sys, logging, re
logging.disable(logging.CRITICAL)
try:
    from loguru import logger as _lg
    _lg.remove()
except Exception:
    pass
from androguard.core.dex import DEX
DEXPATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
d = DEX(open(DEXPATH, "rb").read())

KEY = re.compile(r"transferRide|TransferRide|maybeSendTransferRide|didi|alipay|接驳|AlipayGphone|com\.sdu", re.I)
hits = []
for c in d.get_classes():
    for m in c.get_methods():
        code = m.get_code()
        if not code:
            continue
        try:
            bc = code.get_bc()
        except Exception:
            continue
        txts = []
        for ins in bc.get_instructions():
            out = ins.get_output() if hasattr(ins, "get_output") else ""
            if "const-string" in str(ins.get_name()) and KEY.search(out):
                txts.append(out.strip()[:110])
        if txts:
            hits.append((str(c.get_name()), m.get_name(), txts))

for cls, name, txts in hits:
    print(f"\n### {cls} -> {name}   ({len(txts)} 串)")
    for t in txts[:30]:
        print("   ", t)
print(f"\n总命中方法: {len(hits)}")
