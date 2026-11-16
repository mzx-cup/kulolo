"""批量试多种航班短信格式，找出 resultCount>0 的那种（scene=flight 已确认能分类）。

每条插完看 SmsRegexExtractManager 的 ruleId / resultCount，命中即打印 body。
"""
import subprocess, time, datetime, re

ADB = r"C:\Program Files\ADB\adb.exe"
SERIAL = "ASALE3741B000022"
sys_path = r"D:\代码\phone-remote"
import sys
sys.path.insert(0, sys_path)
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms

dev = Device(serial=SERIAL)


class _R:
    def step(self, t): print("  step:", t)
    def log(self, t): print("   ", t)
    def ok(self, t): print("  ok:", t)
    def shot(self, t): pass
    def tick(self, t): pass


def grab(pat, lines=40):
    out = dev.shell("logcat -d -t 600")
    rx = re.compile(pat, re.I)
    return [l for l in out.splitlines() if rx.search(l) and "ThermalEngine" not in l and "adbd" not in l][-lines:]


# 候选 body：覆盖 date_flight / route / ctrip_leg / paren / range 等组合
CANDS = [
    "您乘坐的11月15日CA1234航班，北京首都T3-上海虹桥T2，13:00起飞。",
    "【东方航空】11月15日MU5101，北京首都T2-上海虹桥T2，起飞13:00，到达15:20。",
    "11月15日 CA1234 北京首都T3-上海虹桥T2 13:00",
    "航班CA1234，11月15日13:00，北京首都T3起飞，上海虹桥T2到达。",
    "CA1234 Y舱 北京首都T3-上海虹桥T2 11月15日 13:00-15:20",
    "【携程】您预订的11月15日CA1234，北京首都T3(13:00)-上海虹桥T2(15:20)。",
    "11月15日13:00 CA1234 北京首都T3-上海虹桥T2 起飞",
    "您的航班11月15日CA1234，北京首都T3至上海虹桥T2，13:00起飞，15:20到达，登机口A12。",
]

ensure_write_sms(dev, _R())
dev_epoch = int(dev.shell("date +%s").strip().split()[-1])
print(f"device epoch {dev_epoch}\n")

for i, body in enumerate(CANDS):
    dev.shell("logcat -c")
    time.sleep(0.3)
    when = datetime.datetime.fromtimestamp(dev_epoch + 60 * (i + 1))
    print(f"--- [{i}] {body}")
    try:
        insert_sms(dev, _R(), sender="10690300", body=body, when=when, restricted=True)
    except Exception as e:
        print("   insert err:", e)
        continue
    time.sleep(4)
    hits = grab(r"SMS percept extract complete|extract complete|resultCount|ruleId=")
    done = [h for h in hits if "extract complete" in h or "resultCount" in h]
    for h in done[-1:]:
        m = re.search(r"ruleId=(\S*)\s+sceneOk=\w+\s+matchedScenes=\[([^\]]*)\]\s+extractOk=(\w+)\s+resultCount=(\d+)", h)
        if m:
            ruleId, scenes, ok, rc = m.groups()
            mark = "HIT" if int(rc) > 0 else "..."
            print(f"   {mark} ruleId={ruleId} scenes={scenes} extractOk={ok} resultCount={rc}")
        else:
            print("   raw:", h[-120:])
    if not done:
        print("   (无 extract complete 日志)")
