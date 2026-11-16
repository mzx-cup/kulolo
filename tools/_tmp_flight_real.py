"""决定性测试2：用真实航班号让状态查询过 Stale，看能否建 FlightRecord + 渲染 + 出卡。
body 用命中格式 struct_flight_cn_date_flight。"""
import subprocess, re, sys, time, json, datetime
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
ep = int(raw(["date", "+%s"]).strip().split()[-1])
when = datetime.datetime.fromtimestamp(ep)
print("device epoch", ep, "->", when)

# 先过期清理旧行程（推时间 + 派 TIME_TICK 不必要，换航班号即可避开去重）
raw(["logcat", "-c"])

# 真实航班 CA1501（北京首都T3 -> 上海虹桥T2，早上），命中 struct_flight_cn_date_flight
body = "11月15日 CA1501 北京首都T3-上海虹桥T2 08:00"
print("=== SMS 播种（真实航班 CA1501）===")
try:
    insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
    print("insert ok")
except Exception as e:
    print("insert err", e)

time.sleep(8)

out = raw(["logcat", "-d", "-t", "5000"], 30)
lines = out.splitlines()
def show(pat, label, limit=30, anti=r"ThermalEngine|StaticManager|PDCPUFT|lmkd"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:280])

show(r"SmsExtractEvent sent.*flight|scene=flight|extractOk", "sms extract", 6)
show(r"flight seed|FlightManager|FlightService|FlightRecord|FlightSeed", "flight pipeline", 25)
show(r"查询未完成|Stale|尝试 PUSH|查询完成|fresh|FlightDetail|FlightApi|FlightDetailResponse", "query status", 15)
show(r"checkSwitch false, service not available|65376|65424|flight_reminder", "switch/tpk gate", 10)
show(r"AITIPS_Flight|AITIPS_Baggage|onCardTrigger|TpkServiceCard|SuggestionServiceCard|FlightRender", "render/card", 20)

# 卡片探测
try:
    import card_probe
    dev2 = dev
    dev2.shell("input keyevent KEYCODE_HOME")
    time.sleep(1)
    nodes = dev2.dump()
    hit = card_probe.find_card_fast(dev2, ["航班","飞行","登机","起飞","CA1501","CA1234","航空","Airport","Flight"], log=lambda *a: None)
    print("\n=== card_probe ===")
    print("hit:", hit.text if hit else "None")
except Exception as e:
    print("card_probe err", e)
