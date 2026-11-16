"""验证 mock 可达性 + FLIGHT_TRIP_STATE 带 eventName 重试。
对照组：同一次会话里派一个 AppSuggestEvent，看 handleListenerData 是否出现（证明 mock 通）。"""
import sys, time, json, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device

SERIAL = "ASALE3741B000022"
dev = Device(serial=SERIAL)
COMP = "com.example.tpk.client/.RuleMockService"
CORE = "core.intent.action.DISPATCH_EVENT"


def shq(s):
    return s.replace("'", "'\\''")


def dispatch(dt, payload):
    js = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    cmd = (f"am start-foreground-service --user 0 -n {COMP} -a '{CORE}' "
           f"--es data_type '{dt}' --es action_type 'listener' "
           f"--es json_data '{shq(js)}'")
    return dev.shell(cmd)


def grab(pat, lines=80):
    out = dev.shell("logcat -d -t 2000")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines()
            if rx.search(l) and "ThermalEngine" not in l and "adbd" not in l][-lines:]


# 1. 对照：AppSuggestEvent（已知能触发 handleListenerData）
dev.shell("logcat -c")
time.sleep(0.3)
print("=== 对照 AppSuggestEvent ===")
print(dispatch("AppSuggestEvent", {"app_list": ["com.autonavi.minimap"]}).strip()[:100])
time.sleep(3)
reach = grab(r"handleListenerData|createTestEvent|RuleActionHandler|AppSuggestEvent")
print("mock 可达性日志:")
for h in reach:
    print("  ", h[-110:])
if not reach:
    print("   (无 → mock 本身不可达)")

# 2. FLIGHT_TRIP_STATE 带 eventName
dev.shell("logcat -c")
time.sleep(0.3)
payload = {
    "eventName": "FlightTripStateEvent",
    "tripId": "test123",
    "flightNo": "CA1234",
    "flightDate": "2026-11-15",
    "depCode": "PEK", "arrCode": "SHA",
    "depCity": "北京", "arrCity": "上海",
    "stage": "SCHEDULED", "status": "SCHEDULED",
    "planDepTime": "2026-11-15 13:00:00",
    "boardGate": "A12", "checkinTable": "C05",
    "timestamp": "2026-11-15 10:00:00",
}
print("\n=== FLIGHT_TRIP_STATE + eventName ===")
print(dispatch("FLIGHT_TRIP_STATE", payload).strip()[:100])
time.sleep(8)
for pat, label in [
    (r"handleListenerData|createTestEvent|FlightTripState|RuleActionHandler", "mock 分发"),
    (r"FlightManager|FlightService|FlightRecord|FlightSeed|flight seed", "FlightService"),
    (r"FlightRender|AITIPS_Flight|FLIGHT_VARIFLIGHT|index_|IslandCard|InfoCard", "渲染"),
    (r"onCardTrigger|TpkServiceCard|SuggestionServiceCard|onShow", "卡片"),
]:
    print(f"\n--- {label} ---")
    hits = grab(pat)
    for h in hits:
        print(h)
    if not hits:
        print("(无)")
