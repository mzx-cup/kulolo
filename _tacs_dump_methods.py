# -*- coding: utf-8 -*-
import zipfile, sys
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
WANT = {
    ("Lwq;", "E"), ("Lwq;", "F"), ("Lwq;", "r"), ("Lwq;", "t"),
    ("Lr8;", "b"), ("Lr8;", "a"), ("Lo31;", "d"),
}

z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_methods.txt", "w", encoding="utf-8")
for c in d.get_classes():
    for m in c.get_methods():
        key = (m.get_class_name(), m.get_name())
        if key not in WANT:
            continue
        OUT.write("=" * 70 + "\n")
        OUT.write("METHOD: %s->%s%s\n" % (m.get_class_name(), m.get_name(), m.get_descriptor()))
        try:
            for i, ins in enumerate(m.get_instructions()):
                OUT.write("  %5d %-26s %s\n" % (i, ins.get_name(), ins.get_output()))
        except Exception as e:
            OUT.write("  DECODE-ERR %r\n" % e)
OUT.close()
print("DONE")
