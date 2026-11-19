import zipfile, re, sys, logging
logging.disable(logging.CRITICAL)
try:
    from androguard.core.dex import DEX
except ImportError:
    from androguard.core.bytecodes.dvm import DalvikVMFormat as DEX

TARGETS = ["filter by intentDefinition", "filter by limit", "filter by callingPkg not match"]
zf = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
dexnames = sorted(n for n in zf.namelist() if n.startswith("classes") and n.endswith(".dex"))
print("dex files:", dexnames, flush=True)
found = {}
for dn in dexnames:
    data = zf.read(dn)
    d = DEX(data)
    for c in d.get_classes():
      for m in c.get_methods():
        if m.get_code() is None:
            continue
        try:
            insns = list(m.get_instructions())
        except Exception:
            continue
        for idx, ins in enumerate(insns):
            nm = ins.get_name()
            if nm.startswith("const-string"):
                out = ins.get_output()
                for t in TARGETS:
                    if t in out:
                        found.setdefault(t, []).append((dn, m.get_class_name(), m.get_name(), m.get_descriptor(), insns, idx))
    print(dn, "parsed. found:", {k: len(v) for k, v in found.items()}, flush=True)

OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_filter.txt", "w", encoding="utf-8")
for t, lst in found.items():
    for dn, cls, name, desc, insns, idx in lst:
        OUT.write("=" * 70 + "\n")
        OUT.write(f"STRING: {t}\nMETHOD: {dn} {cls}->{name}{desc}  ({len(insns)} insns, str@{idx})\n")
        for i, ins in enumerate(insns):
            mark = " <<<" if i == idx else ""
            OUT.write(f"  {i:5d} {ins.get_name():26s} {ins.get_output()}{mark}\n")
OUT.close()
# print windows around the intentDefinition hit and the limit hit
for t in ["filter by intentDefinition", "filter by limit", "filter by callingPkg not match"]:
    for dn, cls, name, desc, insns, idx in found.get(t, []):
        print("=" * 70)
        print("STRING:", t, "| METHOD:", cls + "->" + name + desc, f"| insns={len(insns)} str@{idx}")
        lo = max(0, idx - 90); hi = min(len(insns), idx + 25)
        for i in range(lo, hi):
            mark = " <<<" if i == idx else ""
            print(f"  {i:5d} {ins.get_name():26s} {ins.get_output()}{mark}")
print("full dumps -> _tacs_dump_filter.txt")
