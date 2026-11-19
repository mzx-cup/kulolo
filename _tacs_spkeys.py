
import zipfile, re
apk = r"D:\代码\.dsh-tmp\TransAtomicCore.apk"
z = zipfile.ZipFile(apk)
data = z.read("classes.dex")
pat = re.compile(rb"[\x20-\x7e]{5,}")
seen = set()
for m in pat.finditer(data):
    s = m.group().decode()
    if s.startswith("SP_KEY") or "tpk_version" in s.lower() or "TPK_VERSION" in s or "tpkListVersion" in s or "listVersion" in s.lower():
        if s not in seen:
            seen.add(s)
            print(f"[{m.start()}] {s[:200]}")
