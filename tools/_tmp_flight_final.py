"""航班卡决定性测试：SMS 播种 + FLIGHT_TRIP_STATE 注入 BOARDING 状态，
抓【完整】checkSwitch 行（不截断）+ 是否含 65376 + FlightRender + 卡片。
并 dump 当前 tpkPackageList 里所有 flight/Transfer 相关 serviceId。"""
import subprocess, re, sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def raw(cmd, timeout=25):
    r = subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, text=True,
                       timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout

def dispatch(dt, payload):
    def shq(s):
        return s.replace("'", "'\\''")
    args = ["am", "start-foreground-service", "--user", "0",
            "-n", "com.example.tpk.client/.RuleMockService",
            "-a", "core.intent.action.DISPATCH_EVENT",
            "--es", "data_type", dt, "--es", "action_type", "listener",
            "--es", "json_data", payload]
    r = subprocess.run([ADB, "-s", SER, "shell"] + args, capture_output=True, text=True,
                       timeout=20, encoding="utf-8", errors="replace")
    return (r.stdout + r.stderr)

class _R:
    def step(self,*a,**k): pass
    def ok(self,*a,**k): pass
    def log(self,*a,**k): pass
dev = Device(serial=SER)
ensure_write_sms(dev, _R())

# 设备 epoch
ep = int(raw(["date", "+%s"]).strip().split()[-1])
when = __import__("datetime").datetime.fromtimestamp(ep)

# 1) SMS 播种
body = "11月15日 CA1234 北京首都T3-上海虹桥T2 13:00"
print("=== SMS 播种 ===")
try:
    insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
    print("insert ok")
except Exception as e:
    print("insert err", e)

time.sleep(6)
raw(["logcat", "-c"])

# 2) FLIGHT_TRIP_STATE 注入 BOARDING（卡片最该出的状态之一）
import json
payload = json.dumps({
    "eventName": "FlightTripStateEvent", "tripId": "demo1", "flightNo": "CA1234",
    "flightDate": "2026-11-15", "depCode": "PEK", "arrCode": "SHA",
    "depCity": "北京", "arrCity": "上海", "stage": "BOARDING", "status": "BOARDING",
    "planDepTime": ep*1000 + 3600000, "actDepTime": ep*1000 + 3600000,
    "actArrTime": ep*1000 + 7200000, "baggageId": "", "boardGate": "A12",
    "checkinTable": "C05", "timestamp": ep*1000
}, separators=(",", ":"))
print("\n=== FLIGHT_TRIP_STATE BOARDING ===")
print(dispatch("FLIGHT_TRIP_STATE", payload)[:200])

time.sleep(8)

# 3) 抓诊断
out = raw(["logcat", "-d", "-t", "4000"], 30)
lines = out.splitlines()
def show(pat, label, limit=25, anti=r"ThermalEngine|StaticManager|TACS-DispatchUtil|AppCompat"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:260])

show(r"checkSwitch false, service not available", "checkSwitch service", 3)
show(r"65376|65424", "serviceId 65376/65424", 15)
show(r"FlightManager|FlightService|FlightRender|FlightRecord|FlightSeed|flight seed", "flight pipeline", 20)
show(r"AITIPS_Flight|AITIPS_Baggage|onCardTrigger|TpkServiceCard|SuggestionServiceCard", "render/card", 20)

# 4) tpkPackageList 里所有 flight/transfer serviceId
print("\n=== tpkPackageList flight/transfer serviceId ===")
for l in lines:
    if re.search(r"tpkPackageList|serviceId.*\d{4,}", l) and re.search(r"flight|Transfer|65376|65424|40503|22568", l, re.I):
        print(l[:260])
