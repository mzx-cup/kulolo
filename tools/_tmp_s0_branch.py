"""抓 s0 各分支标记：主卡 sendNormalTrainIntent / replayMain / 接驳 sendTransferRide / transferRide，
判定 b() 时间窗是否命中、X 是否被调。"""
import subprocess, re
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"
r = subprocess.run([ADB,"-s",SER,"shell","logcat","-d","-t","5000"],
                   capture_output=True, text=True, timeout=30, encoding="utf-8", errors="replace")
lines = r.stdout.splitlines()
def show(pat, label, limit=25, anti=r"ThermalEngine|SurfaceFlinger"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]: print(l[:210])

show(r"sendNormalTrainIntent|replayMain|trainTip|indiaTrainTip|checkTrain:", "主卡/分支", 30)
show(r"sendTransferRide|transferRide|Transfer_Ride|maybeSendTransfer", "接驳", 25)
show(r"loadTrainRecord|isEarliestPendingFansTrip|TrainChinaUtils", "China utils", 25)
# 设备当前时钟 + 日志时间跨度
print("\n=== clock ===")
print(subprocess.run([ADB,"-s",SER,"shell","date"],capture_output=True,text=True,timeout=15).stdout.strip())
print("auto_time:", subprocess.run([ADB,"-s",SER,"shell","settings","get","global","auto_time"],capture_output=True,text=True,timeout=15).stdout.strip())
