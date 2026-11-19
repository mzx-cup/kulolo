# -*- coding: utf-8 -*-
import zipfile, re
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
z = zipfile.ZipFile(APK)
d = DEX(z.read("classes.dex"))
pat = re.compile(rb"(?:DELETE|INSERT|SELECT|UPDATE)[^\"']{0,160}", re.I)
hits = []
for s, _ in d.get_strings():
    if "intent_definition_info" in s or ("FROM" in s.upper() and "intent" in s.lower()):
        hits.append(s)
for h in sorted(set(hits)):
    print(repr(h))
