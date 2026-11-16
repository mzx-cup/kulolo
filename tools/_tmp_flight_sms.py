"""探测航班卡的短信播种链路：插一条航班短信，看 FlightManager / FlightService 反应。

与火车卡同源：insert_sms -> SmsRegexExtractManager -> scene=flight -> FlightManager。
复用 scenario_courier.insert_sms（自带冒号转义）。
"""
import sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms

SERIAL = "ASALE3741B000022"
SENDER = "10690300"
BODY = (
    "您乘坐的11月15日CA1234航班，北京首都T3-上海虹桥T2，"
    "13:00起飞，15:20到达。"
)

dev = Device(serial=SERIAL)


class _R:  # insert_sms 会用 r.step/r.log 打点，给个哑 Runner
    def step(self, t):
        print("step:", t)

    def log(self, t):
        print("  ", t)

    def ok(self, t):
        print("ok:", t)


def grab(pat, lines=60):
    import re
    out = dev.shell("logcat -d -t 1200")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines() if rx.search(l) and "adbd" not in l][-lines:]


print("=== 1. WRITE_SMS ===")
print(dev.shell("appops get com.android.shell WRITE_SMS").strip())

print("\n=== 2. 清 logcat ===")
dev.shell("logcat -c")
time.sleep(0.5)

print("\n=== 3. 插航班短信 ===")
import datetime
# ⚠️ 设备时钟（Nov 15）≠ 主机时钟（Nov 13）。短信 date 必须比设备最大短信日期新，
# 否则 SmsDataPercept 的 date>lastSmsDate 扫不到。用设备 epoch 做基准。
dev_epoch = int(dev.shell("date +%s").strip().split()[-1])
when = datetime.datetime.fromtimestamp(dev_epoch + 2)
print("device epoch:", dev_epoch, "-> sms when:", when)
insert_sms(dev, _R(), sender=SENDER, body=BODY, when=when, restricted=True)

print("\n=== 4. 轮询 30 秒看解析 ===")
import re
seen = set()
for i in range(15):
    time.sleep(2)
    for h in grab(r"SmsRegex|SmsDataPercept|SmsExtract|scene=|extractOk|struct_flight|Flight|saveFlight|flight seed"):
        if h not in seen:
            seen.add(h)
            print(h)
    if any("FlightManager" in h or "FlightService" in h or "flight seed" in h for h in seen):
        break
if not seen:
    print("(30 秒内无任何 Sms/Flight 解析日志)")

print("\n=== 5. Flight 数据流 ===")
hits2 = grab(r"FlightManager|FlightService|FlightRender|FlightSeed|FlightStore|AITIPS_Flight|FLIGHT_VARIFLIGHT|FlightFacts|FlightRecord")
for h in hits2:
    print(h)
if not hits2:
    print("(无 Flight 数据流日志)")
