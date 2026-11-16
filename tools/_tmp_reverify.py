"""复核当前固件 flight_reminder serviceId 是否仍错配（re-flash 可能改了），
并查接驳卡前置：didi/alipay 是否已装。"""
import subprocess, re, zipfile, io, os
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def sh(args, timeout=25):
    r = subprocess.run([ADB, "-s", SER] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout

print("=== 设备 ===")
print(sh(["shell","getprop","ro.build.fingerprint"]).strip())
print("fans:", sh(["shell","getprop","persist.sys.fans.support"]).strip())
print("date:", sh(["shell","date"]).strip())

print("\n=== 接驳卡前置：didi/alipay ===")
pkgs = sh(["shell","pm","list","packages"])
for l in pkgs.splitlines():
    if re.search(r"didi|alipay|sdu|yango|taxi|eg\.android|\.AlipayGphone", l, re.I):
        print(" ", l)

print("\n=== 当前固件 core.apk 的 flight serviceId（re-flash 后复核）===")
# pull brain core: atomiccore 在 com.transsion.atomicbrain 里？实际 core 是 atomiccore 包
# 直接 pull /system 下 atomiccore 或从 brain apk 的 assets 取 prebuild
core_paths = [
    "/system/priv-app/TransAtomicCore/TransAtomicCore.apk",
    "/system/app/TransAtomicCore/TransAtomicCore.apk",
    "/tr_system/priv-app/TransAtomicCore/TransAtomicCore.apk",
]
found = None
for p in core_paths:
    ls = sh(["shell","ls","-l",p])
    if "No such" not in ls and ls.strip():
        print("found:", p, ls.strip()[:80])
        found = p
        break
if not found:
    # 用 pm path
    print("pm path atomiccore:", sh(["shell","pm","path","com.transsion.atomicbrain"]).strip()[:200])
    # find
    out = sh(["shell","find","/system","/tr_system","-name","*tomicCore*.apk"], timeout=30)
    print("find:", out[:400])

if found:
    local = r"D:\代码\phone-remote\_tmp_core_now.apk"
    sh(["pull", found, local], timeout=60)
    if os.path.exists(local):
        z = zipfile.ZipFile(local)
        for cand in ["assets/prebuild_settings_definition/prebuild_settings_definition.json",
                     "assets/prebuild_tpk/prebuild_tpk_package_list.json"]:
            if cand in z.namelist():
                d = z.read(cand).decode("utf-8","replace")
                ids = set(re.findall(r'"serviceId":\s*"(\d+)"', d))
                print(f"\n[{cand}]")
                for m in re.finditer(r".{0,50}(flightreminder|65424|65376|AITIPS_Flight).{0,50}", d, re.I):
                    print("  ", m.group(0).replace(chr(10)," ")[:160])
