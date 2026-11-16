"""接驳卡诊断：进程内同步抓 logcat（logcat -c -> 跑流程 -> logcat -d 立刻过滤）。
目标：看 k() 的 per-trip 门到底在哪一步拦掉 s0（FANS_SENDER.contains / isEarliestPendingFansTrip /
loadTrainRecord / 去重 key），以及时间窗 g.a/g.b 有没有被调用。
"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (
    _shq, _target_depart, _body_for, _device_date, _fans_rom,
    SENDER_FANS, SENDER_NON_FANS, TRAIN_NO, MOCK_COMPONENT, CORE_ACTION,
)

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def sh(args):
    return subprocess.run([ADB, "-s", SER] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout

def logcat_clear():
    subprocess.run([ADB, "-s", SER, "logcat", "-c"], capture_output=True, timeout=30)

def logcat_dump(n=2000):
    return subprocess.run([ADB, "-s", SER, "logcat", "-d", "-v", "time", "-t", str(n)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout

def dispatch(dt_name, payload):
    cmd = ["shell", "am", "start-foreground-service", "--user", "0",
           "-n", MOCK_COMPONENT, "-a", CORE_ACTION,
           "--es", "data_type", dt_name, "--es", "action_type", "listener",
           "--es", "json_data", payload]
    return subprocess.run([ADB, "-s", SER] + cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30).stdout.strip()

dev = Device(serial=SER)

class _R:
    """最小 Runner 适配器（ensure_write_sms/insert_sms 需要 r.step/r.ok）"""
    def step(self, t): print("  [step]", t)
    def ok(self, t): print("   OK", t)
    def log(self, t): print("   -", t)
r = _R()

fans = _fans_rom(dev)
sender = SENDER_FANS if fans else SENDER_NON_FANS
print(f"fans={fans} sender={sender}")

# 行程日期 = 今天之后最早一天（+1）
day = _device_date(dev) + dt.timedelta(days=1)
depart = _target_depart(day)  # 该日 18:40
body = _body_for("transfer", day)
print(f"day={day} depart={depart} body={body[:40]}")

print("--- 清 logcat + 写短信 ---")
logcat_clear()
ensure_write_sms(dev, r)
when = dt.datetime.now().timestamp()
insert_sms(dev, r, sender=sender, body=body, when=dt.datetime.fromtimestamp(when), restricted=True)
time.sleep(6)
d1 = logcat_dump(600)
for l in d1.splitlines():
    if re.search(r"saveTrainData|TrainChinaUtils|isFansTrainTip|has cache|departTime", l):
        print("  ", l.strip()[-140:])

# 调时间到发车前 90 分钟
trigger = depart - dt.timedelta(minutes=90)
print(f"--- 调系统时间到 {trigger}（发车前 90min）---")
epoch = int(trigger.timestamp())
sh(["shell", "cmd", "alarm", "set-time", str(epoch * 1000)])
print("   now:", sh(["shell", "date"]).strip())

print("--- 派 TimeTickEvent，立刻抓 logcat ---")
logcat_clear()
out = dispatch("TIME_TICK", "{}")
print("   dispatch:", out[:80])
time.sleep(4)
d2 = logcat_dump(1500)
KEYS = r"TrainChinaUtils|checkTrain|transferRide|sendTransferRide|replayMain|isFansTrainTip|AITIPS_Transfer|onCardTrigger|FANS_SENDER|contains|invalid trainNo|skip|TRAIN_SET|g;->|s0|loadTrain"
hits = [l for l in d2.splitlines() if re.search(r"TrainChinaUtils|checkTrain:|transferRide|sendTransferRide|replayMain|isFansTrainTip|AITIPS_Transfer|onCardTrigger|invalid trainNo|TRAIN_SET|isEarliestPendingFansTrip", l)]
print(f"   命中 {len(hits)} 行：")
for l in hits[-40:]:
    print("  ", l.strip()[-150:])
