# -*- coding: utf-8 -*-
import zipfile, sys
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
nm_count = 0
target = None
for c in d.get_classes():
    for m in c.get_methods():
        nm_count += 1
        try:
            mcls = m.get_class_name()
            mname = m.get_name()
        except Exception as e:
            print("NAME-ERR", repr(e)[:100], file=sys.stderr)
            break
        if mcls == "Lo41;" and mname == "h":
            target = m
print("total methods:", nm_count, "target found:", target is not None)
if target is not None:
    m = target
    co = m.get_code()
    hit = 0
    errs = 0
    first_err = None
    n = 0
    for i, ins in enumerate(co.get_instructions()):
        n += 1
        try:
            out = ins.get_output()
        except Exception as e:
            errs += 1
            if first_err is None:
                first_err = ("get_output", i, repr(e)[:100])
            continue
        if "intentDefinition" in str(out):
            hit += 1
            if hit <= 5:
                print("HIT", i, ins.get_name(), repr(out)[:150])
        if i in (305, 306, 310, 312):
            print("SAMPLE", i, ins.get_name(), "out-type=", type(out).__name__, repr(out)[:120])
    print("insns:", n, "hits:", hit, "errs:", errs, "first_err:", first_err)
