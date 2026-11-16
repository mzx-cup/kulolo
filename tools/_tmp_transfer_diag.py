"""抓 transferRide 分支日志，定位接驳卡为何不出。
markers: transferRide: / AITIPS_Transfer_Ride / maybeSendTransferRide / didi/alipay。"""
import subprocess, re
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def dump(n=4000, timeout=30):
    r = subprocess.run([ADB,"-s",SER,"shell","logcat","-d","-t",str(n)],
                       capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout.splitlines()

lines = dump()
def show(pat, label, limit=30, anti=None):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I) if anti else None
    hits = [l for l in lines if rx.search(l) and not (ax and ax.search(l))]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:220])

show(r"transferRide|Transfer_Ride|TransferRide|maybeSendTransferRide|接驳", "transferRide", 40, anti=r"ThermalEngine|SurfaceFlinger")
show(r"didi|alipay|AlipayGphone|com\.sdu\.didi", "didi/alipay", 20, anti=r"SurfaceFlinger")
show(r"checkTrain|AITIPS_Train|TrainChinaUtils", "train", 30, anti=r"ThermalEngine|SurfaceFlinger")
# installed pkgs for didi/alipay
r = subprocess.run([ADB,"-s",SER,"shell","pm","list","packages"], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
print("\n=== installed didi/alipay pkgs ===")
for l in r.stdout.splitlines():
    if re.search(r"didi|alipay|sdu|eg\.android|AlipayGphone", l, re.I):
        print(" ", l)
