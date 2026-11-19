# -*- coding: utf-8 -*-
import zipfile, traceback
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
out = open(r"D:\\代码\\phone-remote\\_tacs_dump_lo31.txt", "w", encoding="utf-8")
try:
    for c in d.get_classes():
        n = c.get_name()
        if n in ("Lo31;", "Lij0;"):
            for m in c.get_methods():
                out.write("=" * 70 + "\n")
                out.write("METHOD: %s->%s%s\n" % (n, m.get_name(), m.get_descriptor()))
                try:
                    for i, ins in enumerate(m.get_instructions()):
                        out.write("  %5d %-26s %s\n" % (i, ins.get_name(), ins.get_output()))
                except Exception as e:
                    out.write("  DECODE-ERR %r\n" % e)
    # find callers of Lo31;->d and Lij0;->a
    out.write("##### CALLERS #####\n")
    for c in d.get_classes():
        for m in c.get_methods():
            try:
                found = set()
                for ins in m.get_instructions():
                    o = ins.get_output()
                    if "Lo31;->d(" in o or "Lij0;->a(" in o:
                        found.add(o.strip())
                if found:
                    out.write("CALLER %s->%s%s\n" % (m.get_class_name(), m.get_name(), m.get_descriptor()))
                    for f in sorted(found):
                        out.write("    %s\n" % f)
            except Exception:
                continue
except Exception:
    traceback.print_exc(file=out)
out.close()
print("DONE")
