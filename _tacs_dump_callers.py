# -*- coding: utf-8 -*-
import zipfile, traceback
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
out = open(r"D:\\代码\\phone-remote\\_tacs_dump_callers.txt", "w", encoding="utf-8")
targets = ["Lwq;->F(", "Lwq;->E(", "Lwq;->t(", "Lk30;->n("]
try:
    # 1) callers
    out.write("##### CALLERS #####\n")
    for c in d.get_classes():
        for m in c.get_methods():
            try:
                found = set()
                for ins in m.get_instructions():
                    o = ins.get_output()
                    for t in targets:
                        if t in o:
                            found.add(o.strip())
                if found:
                    out.write("CALLER %s->%s%s\n" % (m.get_class_name(), m.get_name(), m.get_descriptor()))
                    for f in sorted(found):
                        out.write("    %s\n" % f)
            except Exception:
                continue
    # 2) dump Lk30;->n body
    out.write("\n##### Lk30;->n BODY #####\n")
    for c in d.get_classes():
        if c.get_name() == "Lk30;":
            for m in c.get_methods():
                if m.get_name() == "n":
                    out.write("METHOD %s->%s%s\n" % (m.get_class_name(), m.get_name(), m.get_descriptor()))
                    try:
                        for i, ins in enumerate(m.get_instructions()):
                            out.write("  %5d %-26s %s\n" % (i, ins.get_name(), ins.get_output()))
                    except Exception as e:
                        out.write("  ERR %r\n" % e)
except Exception:
    traceback.print_exc(file=out)
out.close()
print("DONE")
