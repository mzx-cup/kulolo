"""派 FLIGHT_TRIP_STATE mock（走 RuleMockService），完整字段，抓航班下游链。
stage=SCHEDULED + planDepTime=未来 → 看能不能建 FlightRecord 并渲染。"""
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


def grab(pat, lines=60):
    out = dev.shell("logcat -d -t 1500")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines()
            if rx.search(l) and "ThermalEngine" not in l and "adbd" not in l][-lines:]


# 用 m1.c 全字段构造
payload = {
    "tripId": "test123",
    "flightNo": "CA1234",
    "flightDate": "2026-11-15",
    "depCode": "PEK",
    "arrCode": "SHA",
    "depCity": "北京",
    "arrCity": "上海",
    "stage": "SCHEDULED",
    "status": "SCHEDULED",
    "planDepTime": "2026-11-15 13:00:00",
    "actDepTime": "",
    "actArrTime": "",
    "baggageId": "",
    "boardGate": "A12",
    "checkinTable": "C05",
    "timestamp": "2026-11-15 10:00:00",
}

dev.shell("logcat -c")
time.sleep(0.3)
print("=== 派 FLIGHT_TRIP_STATE ===")
out = dispatch("FLIGHT_TRIP_STATE", payload)
print(out.strip()[:150])

print("\n=== 等 10 秒 ===")
time.sleep(10)
for pat, label in [
    (r"handleListenerData|createTestEvent|FlightTripState|RuleActionHandler", "mock 分发"),
    (r"FlightManager|flight seed|FlightSeed|FlightService|FlightRecord", "FlightService"),
    (r"FlightRender|AITIPS_Flight|FLIGHT_VARIFLIGHT|index_|onClickFlight", "渲染"),
    (r"TpkServiceCard|onCardTrigger|SuggestionServiceCard|WidgetServiceCard|onShow|IslandCard|InfoCard", "卡片"),
]:
    print(f"\n--- {label} ---")
    hits = grab(pat)
    for h in hits:
        print(h)
    if not hits:
        print("(无)")
