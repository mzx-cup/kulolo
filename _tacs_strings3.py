
import zipfile, re
apk = r"D:\代码\.dsh-tmp\TransAtomicCore.apk"
z = zipfile.ZipFile(apk)
data = z.read("classes.dex")
pat = re.compile(rb"[\x20-\x7e]{6,}")
strs = []
for m in pat.finditer(data):
    s = m.group().decode()
    strs.append((m.start(), s))
print("total strings:", len(strs))
needles = ["intent_service_info", "prebuild", "Prebuild", "updateServiceInfo", "getTpkConfigByIntentId", "tpkConfigInfoList", "StaticManager", "widgetService", "service_info", "ServiceInfoList"]
seen = set()
for off, s in strs:
    for n in needles:
        if n in s:
            key = s
            if key in seen:
                continue
            seen.add(key)
            print(f"[{off}] {s[:220]}")
            break
