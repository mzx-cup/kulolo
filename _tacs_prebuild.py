
import zipfile, json
apk = r"D:\代码\.dsh-tmp\TransAtomicCore.apk"
z = zipfile.ZipFile(apk)
names = [n for n in z.namelist() if "prebuild" in n.lower()]
for n in names:
    print("ASSET:", n)
def dump(path, keys):
    try:
        data = json.loads(z.read(path))
    except KeyError:
        print("MISSING", path); return
    s = json.dumps(data, ensure_ascii=False)
    print(f"== {path} len={len(s)}")
    for k in keys:
        idx = 0; hits = 0
        while True:
            i = s.find(k, idx)
            if i < 0: break
            hits += 1
            print(f"  [{k}] @{i}: {s[max(0,i-300):i+400]}")
            idx = i + 1
            if hits >= 3: break
        if hits == 0: print(f"  [{k}] NOT FOUND")
dump("assets/prebuild_widget_service/prebuild_widget_service.json", ["Worship", "SALAT"])
dump("assets/prebuild_tpk/prebuild_tpk_package_list.json", ["Worship", "SALAT"])
