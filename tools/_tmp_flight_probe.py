"""探测航班卡触发链：派 FLIGHT_TRIP_STATE mock 事件，看 logcat 里 FlightManager / FlightService 反应。"""
import subprocess, sys, time, json

ADB = r"C:\Program Files\ADB\adb.exe"
SERIAL = "ASALE3741B000022"
COMP = "com.example.tpk.client/.RuleMockService"
ACTION = "core.intent.action.DISPATCH_EVENT"

def sh(cmd, timeout=30):
    args = cmd.split() if isinstance(cmd, str) else cmd
    r = subprocess.run([ADB, "-s", SERIAL, "shell"] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return (r.stdout or "") + (r.stderr or "")

def dispatch(data_type, payload):
    js = json.dumps(payload, separators=(",", ":"))
    cmd = (f'am start-foreground-service --user 0 -n {COMP} -a "{ACTION}" '
           f'--es "data_type" "{data_type}" --es "action_type" "listener" --es "json_data" \'{js}\'')
    return sh(cmd)

def grab(pat, lines=40):
    import re
    out = sh(["logcat", "-d", "-t", "800"])
    rx = re.compile(pat, re.I)
    hits = [l for l in out.splitlines() if rx.search(l) and "adbd" not in l]
    return hits[-lines:]

print("=== 清 logcat ===")
sh("logcat -c")

print("=== 派 FLIGHT_TRIP_STATE mock 事件 ===")
payload = {
    "tripId": "test123",
    "flightNo": "CA1234",
    "flightDate": "2026-11-15",
    "depCode": "PEK", "arrCode": "SHA",
    "depCity": "北京", "arrCity": "上海",
    "stage": "SCHEDULED",
    "status": "SCHEDULED",
    "boardGate": "A12",
    "checkinTable": "C05",
    "baggageId": "B01",
}
out = dispatch("FLIGHT_TRIP_STATE", payload)
print("dispatch out:", out.strip()[:400])

print("\n=== 等 8 秒看 FlightManager/FlightService 日志 ===")
time.sleep(8)
for ln in grab("FlightManager|FlightService|FlightRender|FlightTrip|flight_|AITIPS_Flight|Baggage|onBusEvent.*[Ff]light|TripState", 60):
    print(ln)

print("\n=== 看有没有 FlightSeed / seed 日志 ===")
for ln in grab("flight seed|FlightSeed|seed |flight_start|flight_trip", 30):
    print(ln)
