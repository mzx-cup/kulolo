import zipfile, json, re
Z = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_core_dev.apk")
j = json.loads(Z.read("assets/prebuild_tpk/prebuild_tpk_package_list.json").decode("utf-8","replace"))
lst = j.get("tpkList") or []
print(f"tpkList 共 {len(lst)} 条；首条字段：{list(lst[0].keys())}")
kw = re.compile(r"batter|power|low|charg|saving|energy|recharge|torch", re.I)
for it in lst:
    s = json.dumps(it, ensure_ascii=False)
    if kw.search(s):
        print(f"\n--- {it.get('serviceId')} ---")
        print(f"  pkg={it.get('pkg')} serviceId={it.get('serviceId')} serviceType={it.get('serviceType')}")
        print(f"  intentIds={it.get('intentIds')}")
        print(f"  downloadUrl={it.get('downloadUrl')} versionCode={it.get('versionCode')} operationStatus={it.get('operationStatus')}")
