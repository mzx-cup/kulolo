"""接驳卡关键验证：用 saveTrainData 实际解析出的 departTime 驱动时钟（depart-45min，稳落 90min 窗口内）。
流程：清 logcat -> 写短信 -> 抓 saveTrainData: departTime=<ms> -> 设时钟到 departTime-45min -> 派 TIME_TICK -> 抓 transferRide:sent / AITIPS_Transfer_Ride。
"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (
    _target_depart, _body_for, _device_date, _fans_rom,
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
print(f"fans={fans} sender={sender} day={day} body={body[:34]}...")

print("--- 写短信，抓 saveTrainData: departTime= ---")
logcat_clear()
ensure_write_sms(dev, r)
insert_sms(dev, r, sender=sender, body=body, when=dt.datetime.now(), restricted=True)
time.sleep(7)
d1 = logcat_dump(800)
dep_ms = None
for l in d1.splitlines():
    m = re.search(r"saveTrainData:\s*departTime=(\d+)", l)
    if m:
        dep_ms = int(m.group(1)); print("   parsed departTime:", l.strip()[-80:])
    if re.search(r"has cache|not fans rom|already departed|invalid data", l):
        print("   !!", l.strip()[-80:])
if dep_ms is None:
    print("!! 没抓到 departTime，终止"); sys.exit(1)

dep = dt.datetime.fromtimestamp(dep_ms/1000)
target = dep - dt.timedelta(minutes=45)   # 稳落 90min 窗口中段
print(f"   depart={dep}  ->  设时钟到 {target}（depart-45min）")
epoch = int(target.timestamp())
sh(["shell", "cmd", "alarm", "set-time", str(epoch * 1000)])
print("   设备时间:", sh(["shell", "date"]).strip())

print("--- 派 TIME_TICK，抓出卡 ---")
logcat_clear()
dispatch("TIME_TICK", "{}")
time.sleep(5)
d2 = logcat_dump(1500)
hits = [l for l in d2.splitlines() if re.search(
    r"TrainChinaUtils|checkTrain:|transferRide|sendTransferRide|replayMain|AITIPS_Transfer|onCardTrigger|enforceDisplay|cancel transfer|TRAIN_SET", l)]
print(f"   命中 {len(hits)} 行：")
for l in hits[-30:]:
    print("  ", l.strip()[-150:])
