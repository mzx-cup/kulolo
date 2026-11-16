"""接驳卡稳健验证：
1) 清陈旧 trip（派 CLEAR_TRAIN_CHECK + 把时钟推到远未来 + 派 TIME_TICK 让 checkTrain 过期清理）
2) 写新短信
3) 抓 saveTrainData: departTime=<ms>（判重 key 只看 train_no，必须先清）
4) 设时钟到 departTime-45min（稳落 90min 窗口中段）
5) 派 TIME_TICK -> 抓 transferRide:sent / AITIPS_Transfer_Ride
"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (
    _body_for, _device_date, _fans_rom,
    SENDER_FANS, SENDER_NON_FANS, MOCK_COMPONENT, CORE_ACTION,
)

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def sh(args):
    return subprocess.run([ADB, "-s", SER] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout

def logcat_clear():
    subprocess.run([ADB, "-s", SER, "logcat", "-c"], capture_output=True, timeout=30)

def logcat_dump(n=1500):
    return subprocess.run([ADB, "-s", SER, "logcat", "-d", "-v", "time", "-t", str(n)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout

def dispatch(dt_name, payload):
    cmd = ["shell", "am", "start-foreground-service", "--user", "0",
           "-n", MOCK_COMPONENT, "-a", CORE_ACTION,
           "--es", "data_type", dt_name, "--es", "action_type", "listener",
           "--es", "json_data", payload]
    return subprocess.run([ADB, "-s", SER] + cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30).stdout.strip()

class _R:
    def step(self, t): print("  [step]", t)
    def ok(self, t): print("   OK", t)
    def log(self, t): print("   -", t)
r = _R()

dev = Device(serial=SER)
fans = _fans_rom(dev)
sender = SENDER_FANS if fans else SENDER_NON_FANS
day = _device_date(dev) + dt.timedelta(days=1)
body = _body_for("transfer", day)
print(f"fans={fans} sender={sender} day={day}")

print("--- 1) 清陈旧 trip：CLEAR_TRAIN_CHECK + 时钟推远 + TIME_TICK ---")
dispatch("CLEAR_TRAIN_CHECK", "{}")
far = dt.datetime.now() + dt.timedelta(days=30)
sh(["shell", "cmd", "alarm", "set-time", str(int(far.timestamp()*1000))])
logcat_clear()
dispatch("TIME_TICK", "{}")
time.sleep(3)
for l in logcat_dump(600).splitlines():
    if re.search(r"removeTripByKey|TRAIN_SET size|cleared|CLEAR", l):
        print("   ", l.strip()[-90:])

print("--- 2) 写新短信 ---")
ensure_write_sms(dev, r)
insert_sms(dev, r, sender=sender, body=body, when=dt.datetime.now(), restricted=True)

print("--- 3) 抓 departTime（轮询 15s）---")
dep_ms = None
for i in range(15):
    time.sleep(1)
    for l in logcat_dump(600).splitlines():
        m = re.search(r"saveTrainData:\s*departTime=(\d+)", l)
        if m:
            dep_ms = int(m.group(1)); break
    if dep_ms: break
if dep_ms is None:
    print("!! 没抓到 departTime。最后日志：")
    for l in logcat_dump(400).splitlines():
        if re.search(r"saveTrain|has cache|not fans|depart|SmsRegex|scene=", l):
            print("   ", l.strip()[-100:])
    sys.exit(1)
dep = dt.datetime.fromtimestamp(dep_ms/1000)
target = dep - dt.timedelta(minutes=45)
print(f"   departTime={dep} -> 设时钟 {target}（depart-45min）")
sh(["shell", "cmd", "alarm", "set-time", str(int(target.timestamp()*1000))])
print("   设备时间:", sh(["shell", "date"]).strip())

print("--- 4) 派 TIME_TICK，抓出卡 ---")
logcat_clear()
dispatch("TIME_TICK", "{}")
time.sleep(6)
d2 = logcat_dump(1500)
hits = [l for l in d2.splitlines() if re.search(
    r"TrainChinaUtils|checkTrain:|transferRide|sendTransferRide|replayMain|AITIPS_Transfer|onCardTrigger|enforceDisplay|cancel transfer|TRAIN_SET|pageId", l)]
print(f"   命中 {len(hits)} 行：")
for l in hits[-30:]:
    print("  ", l.strip()[-150:])
