"""1) 打印 flightreminder(65424) 完整 TPK 条目（含 operationStatus/subGroupKey），对比已加载的 43904。
2) 找设备上 tpk 解包目录，看 flightreminder.tpk 有没有被释放。"""
import zipfile, re, json, subprocess
APK = r"D:\代码\phone-remote\_tmp_core.apk"
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

z = zipfile.ZipFile(APK)
d = z.read("assets/prebuild_tpk/prebuild_tpk_package_list.json").decode("utf-8", "replace")
obj = json.loads(d)

def walk(o, out):
    if isinstance(o, dict):
        if "serviceId" in o and "pkg" in o:
            out.append(o)
        for v in o.values():
            walk(v, out)
    elif isinstance(o, list):
        for v in o:
            walk(v, out)

items = []
walk(obj, items)
print(f"=== tpk 条目总数 {len(items)} ===")
want = {"65424","43904","40503","22568","75932","32792"}
for it in items:
    if str(it.get("serviceId")) in want:
        print(f"\n--- {it.get('pkg')} ---")
        for k in ["serviceId","serviceType","dataVersion","pkg","versionCode","intentIds","subGroupKey","downloadUrl","operationStatus","hostPackageName"]:
            if k in it:
                print(f"  {k}: {it[k]}")

print("\n\n=== 设备 tpk 解包/缓存目录 ===")
for p in ["/data/data/com.transsion.atomicbrain/files",
          "/data/data/com.transsion.atomicbrain/app_tpk",
          "/data/data/com.transsion.atomicbrain/tpk",
          "/data/user/0/com.transsion.atomicbrain/files"]:
    out = subprocess.run([ADB,"-s",SER,"shell","ls","-1",p],capture_output=True,text=True,timeout=15).stdout
    if out.strip() and "No such" not in out:
        print(f"\n[{p}]")
        print(out[:800])

# find flightreminder on device
print("\n=== find flightreminder/flight.tpk on device ===")
out = subprocess.run([ADB,"-s",SER,"shell","find","/data/data/com.transsion.atomicbrain","-name","*flight*"],capture_output=True,text=True,timeout=25).stdout
print(out[:1200] or "(无)")
