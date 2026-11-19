import zipfile, logging
logging.disable(logging.CRITICAL)
try:
    from androguard.core.dex import DEX
except ImportError:
    from androguard.core.bytecodes.dvm import DalvikVMFormat as DEX

zf = zipfile.ZipFile(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
d = DEX(zf.read("classes.dex"))
OUT = open(r"D:\\代码\\phone-remote\\_tacs_dump_wq.txt", "w", encoding="utf-8")
for c in d.get_classes():
    if c.get_name() in ("Lwq;", "Lh60;"):
        OUT.write("=" * 70 + "\nCLASS " + c.get_name() + "\n")
        for m in c.get_methods():
            OUT.write(f"METHOD {m.get_name()}{m.get_descriptor()}\n")
            if m.get_code() is None:
                continue
            try:
                for i, ins in enumerate(m.get_instructions()):
                    OUT.write(f"  {i:5d} {ins.get_name():26s} {ins.get_output()}\n")
            except Exception as e:
                OUT.write(f"  <decode error {e}>\n")
OUT.close()

# print class Lwq method list and full body of l(...)
for c in d.get_classes():
    if c.get_name() == "Lwq;":
        print("=== Lwq; methods:")
        for m in c.get_methods():
            n = 0
            if m.get_code() is not None:
                try:
                    n = sum(1 for _ in m.get_instructions())
                except Exception:
                    n = -1
            print(f"  {m.get_name()}{m.get_descriptor()}  insns={n}")
        for m in c.get_methods():
            if m.get_name() == "l" and "String" in m.get_descriptor():
                print("=== Lwq;->l body:")
                for i, ins in enumerate(m.get_instructions()):
                    print(f"  {i:5d} {ins.get_name():26s} {ins.get_output()}")
print("FULL -> _tacs_dump_wq.txt")
