"""查 isFansTrainTip / saveTrainData，确认发件人是不是被判非 fans trip。"""
import subprocess, re
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"
r = subprocess.run([ADB,"-s",SER,"shell","logcat","-d","-t","5000"],
                   capture_output=True, text=True, timeout=30, encoding="utf-8", errors="replace")
lines = r.stdout.splitlines()
def show(pat, label, limit=30, anti=r"ThermalEngine|SurfaceFlinger"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]: print(l[:210])
show(r"isFansTrainTip|saveTrainData|fans train|FANS_SENDER|senderId", "fans-trip 判定", 30)
show(r"TrainChinaUtils:|checkTrain|transferRide", "china", 25)
