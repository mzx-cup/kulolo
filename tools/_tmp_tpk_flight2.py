"""拉 logcat -d 直接 Python 过滤（避免 sh -c 管道超时）。"""
import subprocess, re
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def dump(n=4000, timeout=30):
    r = subprocess.run([ADB, "-s", SER, "shell", "logcat", "-d", "-t", str(n)],
                       capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout

out = dump()
lines = out.splitlines()
def show(pat, label, limit=30, anti=None):
    rx = re.compile(pat, re.I)
    ax = re.compile(anti, re.I) if anti else None
    hits = [l for l in lines if rx.search(l) and not (ax and ax.search(l))]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:220])

show(r"flight_reminder|65424|flight_variflight|AITIPS_Flight|FlightService|FlightRender|FlightManager|FlightSeed", "flight", 40, anti=r"ThermalEngine|StaticManager")
show(r"CloudTpkDownloader|downloadTpk|tpkPackageList|getTpkConfigByIntentId|checkSwitch false, service", "tpk/switch", 25)
print("\n=== pm flight/tpk pkgs ===")
r = subprocess.run([ADB, "-s", SER, "shell", "pm", "list", "packages"], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
for l in r.stdout.splitlines():
    if re.search(r"tpk|flight|umetrip|variflight|client", l, re.I):
        print(l)
