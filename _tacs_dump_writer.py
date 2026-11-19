# -*- coding: utf-8 -*-
import zipfile, sys
from androguard.core.dex import DEX

APK = r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk"
TARGETS = [
    "filter by intentDefinition",
    "updateIntentDefinitionFromAssets",
    "getPrebuildIntentDefinition",
    "try to fix filter country",
    "try to fix lang",
    "updatePackageAndIntentDefinitionInfo",
    "ensureIntentDefinitionReady",
    "recovered from assets",
    "intentDefinitionInfoMapDb=",
    "deleteIntentDefinition",
]

z = zipfile.ZipFile(APK)
found = {}
for name in z.namelist():
    if not (name.startswith("classes") and name.endswith(".dex")):
        continue
    d = DEX(z.read(name))
    for c in d.get_classes():
        for m in c.get_methods():
            try:
                lines = []
                for i, ins in enumerate(m.get_instructions()):
                    lines.append((i, ins.get_name(), ins.get_output()))
            except Exception:
                continue
            for i, nm, out in lines:
                s = str(out)
                for t in TARGETS:
                    if t in s:
                        found.setdefault(t, []).append((m.get_class_name(), m.get_name(), m.get_descriptor(), lines, i))
print("SUMMARY:", {k: len(v) for k, v in found.items()})

OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_writer.txt", "w", encoding="utf-8")
for t, lst in found.items():
    for cls, name, desc, lines, idx in lst:
        OUT.write("=" * 70 + "\n")
        OUT.write("STRING: %s\nMETHOD: %s->%s%s  (%d insns, str@%d)\n" % (t, cls, name, desc, len(lines), idx))
        lo = max(0, idx - 60); hi = min(len(lines), idx + 25)
        for i in range(lo, hi):
            _, nm2, out2 = lines[i]
            mark = " <<<" if i == idx else ""
            OUT.write("  %5d %-26s %s%s\n" % (i, nm2, out2, mark))
OUT.close()
print("DONE -> _tacs_dump_writer.txt")
