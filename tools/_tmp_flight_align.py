"""决定性测试4：对齐 flightNo —— SMS 播种 CA1501 + FLIGHT_TRIP_STATE 注入 CA1501 DEPARTED，
看能否把 Seeded 航班从 Stale 推到活跃态并渲染出卡。"""
import subprocess, re, sys, time, json, datetime
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
import fast_clock

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def raw(cmd, timeout=25):
    r = subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, text=True,
                       timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout

def dispatch(dt, payload="{}"):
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

# 时间已在 2026-11-15 07:00（上轮设的）。确认
print("date:", raw(["date"]).strip())
ep = int(raw(["date", "+%s"]).strip().split()[-1])
when = datetime.datetime.fromtimestamp(ep)

raw(["logcat", "-c"])
# 1) SMS 播种 CA1501
body = "11月15日 CA1501 北京首都T3-上海虹桥T2 08:00"
print("=== SMS 播种 CA1501 ===")
insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
time.sleep(5)

# 2) FLIGHT_TRIP_STATE 注入 CA1501 DEPARTED（已起飞，活跃态）
payload = json.dumps({
    "eventName": "FlightTripStateEvent", "tripId": "CA1501_2026-11-15",
    "flightNo": "CA1501", "flightDate": "2026-11-15",
    "depCode": "PEK", "arrCode": "SHA", "depCity": "北京", "arrCity": "上海",
    "stage": "DEPARTED", "status": "DEPARTED",
    "planDepTime": ep*1000 - 1800000, "actDepTime": ep*1000 - 1800000,
    "actArrTime": ep*1000 + 5400000, "baggageId": "B05",
    "boardGate": "A12", "checkinTable": "C05", "timestamp": ep*1000
}, separators=(",", ":"))
print("=== FLIGHT_TRIP_STATE CA1501 DEPARTED ===")
print(dispatch("FLIGHT_TRIP_STATE", payload)[:150])
time.sleep(8)

# 3) 派 TIME_TICK 再触发重查
print("=== TIME_TICK ===")
dispatch("TIME_TICK", "{}")
time.sleep(8)

out = raw(["logcat", "-d", "-t", "5000"], 30)
lines = out.splitlines()
def show(pat, label, limit=22, anti=r"ThermalEngine|StaticManager|PDCPUFT|lmkd|KunPeng|AI_ELLA|app_process|dex2oat|AconfigPackage|UiAutomation"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:280])

show(r"flight seed|FlightManager|FlightService|FlightRecord|FlightSeed|FlightTripState", "flight pipeline", 22)
show(r"查询未完成|Stale|尝试 PUSH|查询完成|queryOnce|FlightApi|DEPARTED|BOARDING|FlightDetail|活跃|render", "query/state", 15)
show(r"checkSwitch false, service not available|65376|65424|flight_reminder|switchKey", "switch/tpk gate", 10)
show(r"AITIPS_Flight|AITIPS_Baggage|onCardTrigger|TpkServiceCard|SuggestionServiceCard|FlightRender|onCardExposed", "render/card", 20)

try:
    import card_probe
    dev.shell("input keyevent KEYCODE_HOME"); time.sleep(1)
    hit = card_probe.find_card_fast(dev, ["航班","飞行","登机","起飞","CA1501","航空","Airport","Flight","值机","登机口","行李"], log=lambda *a: None)
    print("\n=== card_probe ===\nhit:", hit.text if hit else "None")
except Exception as e:
    print("card_probe err", e)
