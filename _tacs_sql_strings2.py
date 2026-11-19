# -*- coding: utf-8 -*-
import zipfile, re, traceback
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
out = open(r"D:\\代码\\phone-remote\\_tacs_sql_strings.out", "w", encoding="utf-8")
try:
    strs = d.get_strings()
    out.write("get_strings type=%s len=%s\n" % (type(strs), len(strs)))
    hits = set()
    for s in strs:
        try:
            if isinstance(s, (list, tuple)):
                s = s[-1] if s else ""
            s = str(s)
        except Exception:
            continue
        u = s.upper()
        if "INTENT_DEFINITION_INFO" in u or "INTENT_SERVICE_INFO" in u or "AVAILABLE_INTENT_INFO" in u:
            hits.add(s)
        elif ("DELETE FROM" in u or "INSERT INTO" in u or "UPDATE " in u) and "INTENT" in u:
            hits.add(s)
    for h in sorted(hits):
        out.write(repr(h) + "\n")
except Exception:
    traceback.print_exc(file=out)
out.close()
print("DONE")
