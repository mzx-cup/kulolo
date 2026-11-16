"""组合测试：先 SMS 播种（命中格式）建 FlightRecord，再派 FLIGHT_TRIP_STATE 注入状态，
抓全部 flight 日志 + 卡片。这是出卡的完整流程。"""
import sys, time, json, datetime, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms

SERIAL = "ASALE3741B000022"
dev = Device(serial=SERIAL)
COMP = "com.example.tpk.client/.RuleMockService"
CORE = "core.intent.action.DISPATCH_EVENT"


class _R:
    def step(self, t): print("  step:", t)
    def log(self, t): print("   ", t)
    def ok(self, t): print("  ok:", t)


def shq(s):
    return s.replace("'", "'\\''")


def dispatch(dt, payload):
    js = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return dev.shell(
        f"am start-foreground-service --user 0 -n {COMP} -a '{CORE}' "
        f"--es data_type '{dt}' --es action_type 'listener' "
        f"--es json_data '{shq(js)}'")


def grab(pat, lines=80):
    out = dev.shell("logcat -d -t 2500")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines()
            if rx.search(l) and "ThermalEngine" not in l and "adbd" not in l][-lines:]


ensure_write_sms(dev, _R())
dev_epoch = int(dev.shell("date +%s").strip().split()[-1])
dev.shell("logcat -c")
time.sleep(0.3)

# 1. SMS 播种（命中 struct_flight_cn_date_flight）
body = "11月15日 CA1234 北京首都T3-上海虹桥T2 13:00"
when = datetime.datetime.fromtimestamp(dev_epoch + 3600)
print("=== 1. SMS 播种 ===", body)
insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
time.sleep(6)

# 2. FLIGHT_TRIP_STATE 注入状态（SCHEDULED + 未来 planDepTime）
dev_now = int(dev.shell("date +%s").strip().split()[-1])
payload = {
    "eventName": "FlightTripStateEvent", "tripId": "test123",
    "flightNo": "CA1234", "flightDate": "2026-11-15",
    "depCode": "PEK", "arrCode": "SHA", "depCity": "北京", "arrCity": "上海",
    "stage": "SCHEDULED", "status": "SCHEDULED",
    "planDepTime": (dev_now + 7200) * 1000,
    "actDepTime": 0, "actArrTime": 0,
    "baggageId": "", "boardGate": "A12", "checkinTable": "C05",
    "timestamp": dev_now * 1000,
}
print("=== 2. FLIGHT_TRIP_STATE 注入状态 ===")
dispatch("FLIGHT_TRIP_STATE", payload)
time.sleep(10)

for pat, label in [
    (r"SMS percept extract complete|SmsExtractEvent sent|flight seed|FlightSeed", "SMS 播种"),
    (r"FlightManager|FlightService|FlightRecord|查询未完成|尝试 PUSH|seed CA|flight_", "FlightService"),
    (r"FlightTripState|onBusEvent.*Flight", "状态事件"),
    (r"FlightRender|AITIPS_Flight|FLIGHT_VARIFLIGHT|index_|IslandCard|InfoCard|onClickFlight", "渲染"),
    (r"onCardTrigger|TpkServiceCard|SuggestionServiceCard|WidgetServiceCard|onShow|onCardExposed", "卡片"),
]:
    print(f"\n--- {label} ---")
    hits = grab(pat)
    for h in hits:
        print(h)
    if not hits:
        print("(无)")
