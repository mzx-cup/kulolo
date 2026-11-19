# -*- coding: utf-8 -*-
"""day_shift=8 验证轮：全程 logcat，跑 sw.run(day_shift=8) 确认 ability 21 过、出卡。"""
import subprocess, sys, threading, datetime, traceback
sys.path.insert(0, r"D:\代码\phone-remote")
import scenario_worship_mode as sw

SERIAL = "ASALE3741B000022"
STAMP = datetime.datetime.now().strftime("%m%d_%H%M%S")
LOG = rf"D:\代码\phone-remote\_worship_logs\verify_{STAMP}.log"
print("logcat ->", LOG, flush=True)
lf = open(LOG, "w", encoding="utf-8", errors="replace")
proc = subprocess.Popen(
    ["adb", "-s", SERIAL, "logcat", "-v", "time", "-b", "all"],
    stdout=lf, stderr=subprocess.STDOUT)
def _drain():
    try:
        proc.wait()
    except Exception:
        pass
threading.Thread(target=_drain, daemon=True).start()

from phone_ctl import Device
from scenario_birthday import Runner
dev = Device(SERIAL)
r = Runner(dev)
dev.log = r.log

try:
    DS = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    print("day_shift =", DS, flush=True)
    out = sw.run(dev, day_shift=DS)
    print("RUN OK: triggered=%s where=%s" % (out.get("triggered"), out.get("where")), flush=True)
    print("RESULT", {"trigger_date": out.get("trigger_date"), "target": out.get("target"),
                     "prayer": out.get("prayer"), "hit": (out.get("checks") or [{}])[0].get("hit")}, flush=True)
except Exception as e:
    print("RUN FAIL:", type(e).__name__, e, flush=True)
    traceback.print_exc()
finally:
    import time
    time.sleep(2)
    proc.terminate()
    lf.close()
    tail = []
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                if ("10098" in line or "MinTimeInterval" in line or "MaxCount" in line
                        or "Worship" in line or "match:sb=" in line
                        or "AITIPS_Worship_Mode" in line or "onCardExposed" in line):
                    tail.append(line.rstrip())
    except Exception as e:
        print("tail read fail:", e)
    print("--- ability tail (%d) ---" % len(tail), flush=True)
    for line in tail[-60:]:
        print(line, flush=True)
