import zipfile, re, logging
logging.disable(logging.CRITICAL)
try:
    from androguard.core.dex import DEX
except ImportError:
    from androguard.core.bytecodes.dvm import DalvikVMFormat as DEX

TARGETS = ["filter by intentDefinition", "filter by limit", "filter by callingPkg not match", "filter by updateTime"]
zf = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
dexnames = sorted(n for n in zf.namelist() if n.startswith("classes") and n.endswith(".dex"))
found = {}
for dn in dexnames:
    d = DEX(zf.read(dn))
    for c in d.get_classes():
        for m in c.get_methods():
            if m.get_code() is None:
                continue
            try:
                lines = []
                for i, ins in enumerate(m.get_instructions()):
                    lines.append((i, ins.get_name(), ins.get_output()))
            except Exception:
                continue
            for i, nm, out in lines:
                if nm.startswith("const-string"):
                    for t in TARGETS:
                        if t in out:
                            found.setdefault(t, []).append((dn, m.get_class_name(), m.get_name(), m.get_descriptor(), lines, i))
    print(dn, "parsed. found:", {k: len(v) for k, v in found.items()}, flush=True)

OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_filter.txt", "w", encoding="utf-8")
for t, lst in found.items():
    for dn, cls, name, desc, lines, idx in lst:
        OUT.write("=" * 70 + "\n")
        OUT.write(f"STRING: {t}\nMETHOD: {dn} {cls}->{name}{desc}  ({len(lines)} insns, str@{idx})\n")
        for i, nm, out in lines:
            mark = " <<<" if i == idx else ""
            OUT.write(f"  {i:5d} {nm:26s} {out}{mark}\n")
OUT.close()

t = "filter by intentDefinition"
for dn, cls, name, desc, lines, idx in found[t]:
    print("METHOD:", cls + "->" + name + desc, f"insns={len(lines)} str@{idx}")
    lo = max(0, idx - 95); hi = min(len(lines), idx + 20)
    for i in range(lo, hi):
        _, nm, out = lines[i]
        mark = " <<<" if i == idx else ""
        print(f"  {i:5d} {nm:26s} {out}{mark}")
print("FULL DUMP -> _tacs_dump_filter.txt")
