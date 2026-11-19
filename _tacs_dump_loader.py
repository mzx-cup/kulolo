import zipfile, logging
logging.disable(logging.CRITICAL)
try:
    from androguard.core.dex import DEX
except ImportError:
    from androguard.core.bytecodes.dvm import DalvikVMFormat as DEX

NEEDLE = "intentDefinitionInfoMapDb"
NEEDLE2 = "collectConfigInfo: collect combined data"
zf = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
d = DEX(zf.read("classes.dex"))
hits = []
for c in d.get_classes():
    for m in c.get_methods():
        if m.get_code() is None:
            continue
        try:
            lines = [(i, ins.get_name(), ins.get_output()) for i, ins in enumerate(m.get_instructions())]
        except Exception:
            continue
        for i, nm, out in lines:
            if nm.startswith("const-string") and (NEEDLE in out or NEEDLE2 in out):
                hits.append((c.get_name(), m.get_name(), m.get_descriptor(), lines, i, out))

for cls, name, desc, lines, idx, out in hits:
    print("=" * 70)
    print(f"HIT {cls}->{name}{desc}  str@{idx}: {out}")
    lo = max(0, idx - 40); hi = min(len(lines), idx + 60)
    for i in range(lo, hi):
        _, nm, o = lines[i]
        mark = " <<<" if i == idx else ""
        print(f"  {i:5d} {nm:26s} {o}{mark}")

print()
print("=" * 70)
print("=== Lwq;->B body:")
for c in d.get_classes():
    if c.get_name() == "Lwq;":
        for m in c.get_methods():
            if m.get_name() == "B":
                for i, ins in enumerate(m.get_instructions()):
                    print(f"  {i:5d} {ins.get_name():26s} {ins.get_output()}")
