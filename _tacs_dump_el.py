# -*- coding: utf-8 -*-
import zipfile, sys
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_el.txt", "w", encoding="utf-8")
for c in d.get_classes():
    if c.get_name() not in ("Lel;", "Lm2;"):
        continue
    for m in c.get_methods():
        OUT.write("=" * 70 + "\n")
        OUT.write("METHOD: %s->%s%s\n" % (m.get_class_name(), m.get_name(), m.get_descriptor()))
        try:
            for i, ins in enumerate(m.get_instructions()):
                OUT.write("  %5d %-26s %s\n" % (i, ins.get_name(), ins.get_output()))
        except Exception as e:
            OUT.write("  DECODE-ERR %r\n" % e)
OUT.close()
print("DONE")
