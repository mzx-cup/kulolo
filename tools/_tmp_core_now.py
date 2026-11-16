"""pull 新固件 TransAtomicCore.apk，复核 flight_reminder serviceId。"""
import subprocess, re, zipfile, os
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"
CORE = "/tr_system/app/TransAtomicCore/TransAtomicCore.apk"
local = r"D:\代码\phone-remote\_tmp_core_now.apk"

r = subprocess.run([ADB,"-s",SER,"pull",CORE,local],capture_output=True,text=True,timeout=90,encoding="utf-8",errors="replace")
print(r.stdout[:200], r.stderr[:200])
print("size:", os.path.getsize(local) if os.path.exists(local) else "MISSING")

z = zipfile.ZipFile(local)
print("entries:", len(z.namelist()))
for cand in ["assets/prebuild_settings_definition/prebuild_settings_definition.json",
             "assets/prebuild_tpk/prebuild_tpk_package_list.json"]:
    if cand in z.namelist():
        d = z.read(cand).decode("utf-8","replace")
        print(f"\n===== {cand} =====")
        for m in re.finditer(r".{0,60}(flightreminder|65424|65376|AITIPS_Flight_Reminder).{0,60}", d, re.I):
            print("  ", " ".join(m.group(0).split())[:180])
    else:
        print(f"[缺] {cand}")
        # 列出 prebuild 相关
        for n in z.namelist():
            if "prebuild" in n.lower() and n.endswith(".json"):
                print("  候选:", n)
