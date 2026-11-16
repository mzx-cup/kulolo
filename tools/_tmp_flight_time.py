"""决定性测试3：把系统时间调到航班起飞前 1 小时（2026-11-15 07:00），
让航班进入活跃窗口（BOARDING/check-in），重发 SMS 或派 TIME_TICK 重查，看能否渲染出卡。
"""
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

# 1) 系统时间调到 2026-11-15 07:00（航班 CA1501 08:00 起飞前 1h）
target = datetime.date(2026, 11, 15)
print("=== set system time -> 2026-11-15 07:00 ===")
ok = fast_clock.set_datetime(dev, target, 7, 0)
print("fast_clock:", ok)
print("device date now:", raw(["date"]).strip())
# 关自动时间，避免被网络拉回
raw(["settings", "put", "global", "auto_time", "0"])

# 2) 用此时的设备 epoch 重发短信（去重只看 train_no，航班可能看 flightNo+date，换 15 号）
ep = int(raw(["date", "+%s"]).strip().split()[-1])
when = datetime.datetime.fromtimestamp(ep)
raw(["logcat", "-c"])
body = "11月15日 CA1501 北京首都T3-上海虹桥T2 08:00"
print("=== SMS 重播（航班 CA1501，时间在起飞前 1h）===")
try:
    insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
    print("insert ok")
except Exception as e:
    print("insert err", e)

# 3) 派 TIME_TICK 触发重查
time.sleep(4)
print("=== TIME_TICK ===")
print(dispatch("TIME_TICK", "{}")[:120])
time.sleep(8)

out = raw(["logcat", "-d", "-t", "5000"], 30)
lines = out.splitlines()
def show(pat, label, limit=25, anti=r"ThermalEngine|StaticManager|PDCPUFT|lmkd|TACS-Dispatch"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:280])

show(r"flight seed|FlightManager|FlightService|FlightRecord|FlightSeed", "flight pipeline", 20)
show(r"查询未完成|Stale|尝试 PUSH|查询完成|queryOnce|FlightApi|BOARDING|DEPARTED|check.?in", "query/state", 15)
show(r"checkSwitch false, service not available|65376|65424|flight_reminder", "switch/tpk gate", 8)
show(r"AITIPS_Flight|AITIPS_Baggage|onCardTrigger|TpkServiceCard|SuggestionServiceCard|FlightRender|onCardExposed", "render/card", 20)

try:
    import card_probe
    dev.shell("input keyevent KEYCODE_HOME"); time.sleep(1)
    hit = card_probe.find_card_fast(dev, ["航班","飞行","登机","起飞","CA1501","航空","Airport","Flight","值机","登机口"], log=lambda *a: None)
    print("\n=== card_probe ===\nhit:", hit.text if hit else "None")
except Exception as e:
    print("card_probe err", e)
