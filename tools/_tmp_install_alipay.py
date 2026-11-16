"""装支付宝（接驳卡前置）：从共享盘 xapk install-multiple。
复用 scenario_app_suggest 的 _install_xapk 逻辑。"""
import subprocess, sys, os, zipfile, tempfile, shutil
sys.path.insert(0, r"D:\代码\phone-remote")
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"
SHARE = r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk"
XAPK = os.path.join(SHARE, "Alipay_12.12.36.7600_APKPure.xapk")

def sh(args, timeout=60):
    r = subprocess.run([ADB, "-s", SER] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return (r.stdout + r.stderr)

print("xapk exists:", os.path.exists(XAPK), os.path.getsize(XAPK) if os.path.exists(XAPK) else 0)

# 已装？
pk = sh(["shell","pm","list","packages"])
if any("AlipayGphone" in l or "eg.android" in l for l in pk.splitlines()):
    print("alipay 已安装，跳过")
else:
    tmp = tempfile.mkdtemp(prefix="xapk_alipay_")
    try:
        with zipfile.ZipFile(XAPK) as z:
            z.extractall(tmp)
        # 找 split apks
        apks = []
        for root, _, files in os.walk(tmp):
            for f in files:
                if f.endswith(".apk"):
                    apks.append(os.path.join(root, f))
        # base + config 优先排序
        apks.sort(key=lambda p: (0 if "base" in os.path.basename(p).lower() else 1, os.path.basename(p)))
        print(f"split apks ({len(apks)}):", [os.path.basename(a) for a in apks][:12])
        print("\ninstall-multiple ...")
        out = sh(["install-multiple","-r","-t","-d"] + apks, timeout=180)
        print(out[-600:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# 复核
pk = sh(["shell","pm","list","packages"])
print("\n=== alipay 复核 ===")
for l in pk.splitlines():
    if "AlipayGphone" in l or "eg.android" in l:
        print(" ", l)
