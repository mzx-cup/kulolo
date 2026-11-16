"""接驳卡终极验证（修正时钟/去重/抓日志三坑）：
1) 清陈旧 trip：把时钟推到远未来(旧行程+1h 之后)派 TIME_TICK 让 checkTrain removeTripByKey
2) 用**设备时钟**作 SMS date（不是宿主 now），写新短信
3) logcat -f 抓全量 -> 解析 saveTrainData: departTime=<ms>
4) 设时钟到 departTime-45min（落 90min 窗口中段）
5) 派 TIME_TICK -> 抓 transferRide:sent / AITIPS_Transfer_Ride / onCardTrigger
"""
import sys, time, subprocess, datetime as dt, re, threading
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (
    _body_for, _device_date, _fans_rom,
    SENDER_FANS, SENDER_NON_FANS, MOCK_COMPONENT, CORE_ACTION,
)
ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"
LOG = r"D:\代码\phone-remote\_tmp_tlog.txt"

def sh(args):
    return subprocess.run([ADB, "-s", SER] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout

def set_clock(dtobj):
    sh(["shell", "cmd", "alarm", "set-time", str(int(dtobj.timestamp()*1000))])

def dev_epoch():
    return int(sh(["shell", "date", "+%s"]).strip().split()[-1])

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
print(f"fans={fans} sender={sender} body_day={day}")

# 用 logcat -f 后台抓全量
subprocess.run([ADB, "-s", SER, "logcat", "-c"], capture_output=True, timeout=30)
fproc = subprocess.Popen([ADB, "-s", SER, "logcat", "-v", "time"], stdout=open(LOG, "w", encoding="utf-8", errors="replace"), stderr=subprocess.DEVNULL)

print("--- 1) 清陈旧 trip（时钟推远 + TIME_TICK）---")
set_clock(dt.datetime.now() + dt.timedelta(days=30))
dispatch("TIME_TICK", "{}")
time.sleep(3)

print("--- 2) 用设备时钟写新短信 ---")
set_clock(dt.datetime.now() - dt.timedelta(minutes=5))  # 回到近期，让短信 date 可用
time.sleep(1)
ep = dev_epoch()
when = dt.datetime.fromtimestamp(ep)
ensure_write_sms(dev, r)
insert_sms(dev, r, sender=sender, body=body, when=when, restricted=True)

print("--- 3) 等 departTime（12s）---")
dep_ms = None
for i in range(12):
    time.sleep(1)
    txt = open(LOG, encoding="utf-8", errors="replace").read()
    for l in txt.splitlines():
        m = re.search(r"saveTrainData:\s*departTime=(\d+)", l)
        if m:
            dep_ms = int(m.group(1)); break
    if dep_ms: break
if dep_ms is None:
    print("!! 没抓到 departTime；相关日志：")
    for l in open(LOG, encoding="utf-8", errors="replace").read().splitlines():
        if re.search(r"saveTrain|has cache|not fans|depart|SmsRegex|scene=|extract", l):
            print("   ", l.strip()[-110:])
    fproc.kill(); sys.exit(1)
dep = dt.datetime.fromtimestamp(dep_ms/1000)
target = dep - dt.timedelta(minutes=45)
print(f"   departTime={dep} -> 时钟 {target}")
set_clock(target)

print("--- 4) TIME_TICK 出卡 ---")
dispatch("TIME_TICK", "{}")
time.sleep(7)
fproc.kill()
txt = open(LOG, encoding="utf-8", errors="replace").read()
hits = [l for l in txt.splitlines() if re.search(
    r"TrainChinaUtils|checkTrain:|transferRide|sendTransferRide|replayMain|AITIPS_Transfer|onCardTrigger|enforceDisplay|cancel|TRAIN_SET|pageId", l)]
print(f"   命中 {len(hits)} 行：")
for l in hits[-35:]:
    print("  ", l.strip()[-150:])
