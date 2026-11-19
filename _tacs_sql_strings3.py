# -*- coding: utf-8 -*-
import zipfile
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
out = open(r"D:\\代码\\phone-remote\\_tacs_sql_strings2.out", "w", encoding="utf-8")
for s in d.get_strings():
    u = s.upper()
    if "DUMP" in u and ("INTENT" in u or "DEFINITION" in u or "CONFIG" in u or "SERVICE" in u):
        out.write(repr(s) + "\n")
out.write("----- cloud method strings -----" + "\n")
for s in d.get_strings():
    if "updateIntentDefinitionFromCloud" in s or "cloudIntentDefinition" in s or "intentVerification" in s.lower():
        out.write(repr(s) + "\n")
out.close()
print("DONE")
