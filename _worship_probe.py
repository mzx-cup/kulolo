"""礼拜模式排障探针：全程 logcat + 完整 run()，复现二次触发失败并抓 ability 评估证据。"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scenario_worship_mode as sw
from phone_ctl import Device

SERIAL = "ASALE3741B000022"
LOGDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_worship_logs")
os.makedirs(LOGDIR, exist_ok=True)
stamp = time.strftime("%m%d_%H%M%S")
log_path = os.path.join(LOGDIR, "probe_%s.log" % stamp)

print("logcat ->", log_path, flush=True)
f = open(log_path, "w", encoding="utf-8", errors="replace")
proc = subprocess.Popen(
    ["adb", "-s", SERIAL, "logcat", "-v", "time", "-b", "all"],
    stdout=f, stderr=subprocess.DEVNULL)
try:
    dev = Device(SERIAL)
    out = sw.run(dev)
    print("RUN OK:", out, flush=True)
except Exception as e:
    print("RUN FAIL:", type(e).__name__, e, flush=True)
finally:
    time.sleep(2)
    proc.terminate()
    f.close()

# 提取 rule 10098 相关评估行
try:
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()
except Exception as e:
    print("read log fail:", e)
    lines = []
hits = [l for l in lines if ("10098" in l or "Worship" in l or "worship" in l
                             or "MinTimeInterval" in l or "MonthMaxCount" in l
                             or "MaxCountAbility" in l)]
print("=== %d ability/10098 lines (of %d) ===" % (len(hits), len(lines)))
for l in hits[-120:]:
    print(l.rstrip()[:220])
