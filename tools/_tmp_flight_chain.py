"""用命中的 body 播种，抓完整航班下游链：FlightManager.f -> FlightService -> FlightRender -> AITIPS_Flight_Reminder。
"""
import sys, time, datetime, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms

SERIAL = "ASALE3741B000022"
dev = Device(serial=SERIAL)


class _R:
    def step(self, t): print("  step:", t)
    def log(self, t): print("   ", t)
    def ok(self, t): print("  ok:", t)


def grab(pat, lines=80):
    out = dev.shell("logcat -d -t 1500")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines()
            if rx.search(l) and "ThermalEngine" not in l and "adbd" not in l][-lines:]


# 命中格式 [4]：airline 规则，含航班号+舱等+起降+日期+起降时间
BODY = "CA1234 Y舱 北京首都T3-上海虹桥T2 11月15日 13:00-15:20"

ensure_write_sms(dev, _R())
dev.shell("logcat -c")
time.sleep(0.3)
epoch = int(dev.shell("date +%s").strip().split()[-1])
when = datetime.datetime.fromtimestamp(epoch + 120)
print(f"=== 播种 body={BODY!r} when={when} ===")
insert_sms(dev, _R(), sender="10690300", body=BODY, when=when, restricted=True)

print("\n=== 等 10 秒抓下游链 ===")
time.sleep(10)
for pat, label in [
    (r"SmsRegexExtractManager|resultCount|FlightManager|flight seed|FlightSeed", "解析+播种"),
    (r"FlightService|FlightStore|FlightRecord|FlightFacts|seed ", "FlightService"),
    (r"FlightRender|AITIPS_Flight|FLIGHT_VARIFLIGHT|onClickFlight|index_", "渲染"),
    (r"TpkServiceCard|onCardTrigger|SuggestionServiceCard|WidgetServiceCard|onShow", "卡片"),
]:
    print(f"\n--- {label} ---")
    hits = grab(pat)
    for h in hits:
        print(h)
    if not hits:
        print("(无)")
