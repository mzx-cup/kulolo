
import logging, sys
logging.disable(logging.CRITICAL)
from androguard.core.dex import DEX
apk = r"D:\代码\.dsh-tmp\TransAtomicCore.apk"
import zipfile
z = zipfile.ZipFile(apk)
d = DEX(z.read("classes.dex"))
targets = ["SP_KEY_ASSETS_TPK_VERSION", "getPrebuildTpkList", "prebuildTpkToDownloadInfo", "updateTpkDownloadInfoFromCloud", "SP_KEY_CLOUD_TPK_VERSION"]
out = open(r"D:\代码\phone-remote\_tacs_dump_tpk.txt", "w", encoding="utf-8")
count = 0
for c in d.get_classes():
    for m in c.get_methods():
        code = m.get_code()
        if code is None:
            continue
        lines = []
        hit = False
        try:
            for i, ins in enumerate(m.get_instructions()):
                outp = ins.get_output()
                lines.append((i, ins.get_name(), outp))
                if "const-string" in ins.get_name() and any(t in outp for t in targets):
                    hit = True
        except Exception:
            continue
        if hit:
            count += 1
            out.write(f"\n===== {c.get_name()} -> {m.get_name()}{m.get_descriptor()} ({len(lines)} insns)\n")
            for i, name, outp in lines:
                out.write(f"  {i}: {name} {outp}\n")
out.close()
print("methods dumped:", count)
