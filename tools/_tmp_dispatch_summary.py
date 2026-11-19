import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 尝试通过 brain debug 服务派发总结卡事件
# 先看看 debug 服务支持哪些 action
print("=== debug service actions ===")
print(sh("dumpsys package com.transsion.atomicbrain | grep -A5 'debug.DebugService'"))

# 尝试派发年度总结事件
print("\n=== dispatch yearly summary event ===")
event_json = json.dumps({
    "event_type": "ANNUAL_SUMMARY",
    "intent_id": "transsion.intent.aitips.AITIPS_ANNUAL_SUMMARY"
})
print(sh(f"am startservice -a brain.intent.action.DISPATCH_EVENT -n com.transsion.atomicbrain/.debug.DebugService --es event '{event_json}'"))

# 也尝试 monthly
print("\n=== dispatch monthly summary event ===")
event_json2 = json.dumps({
    "event_type": "MONTHLY_SUMMARY",
    "intent_id": "transsion.intent.aitips.AITIPS_MONTHLY_SUMMARY"
})
print(sh(f"am startservice -a brain.intent.action.DISPATCH_EVENT -n com.transsion.atomicbrain/.debug.DebugService --es event '{event_json2}'"))

# 检查 logcat 看是否有反应
time.sleep(3)
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "50"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["summary", "annual", "monthly", "dispatch", "sendintent", "aitips"]):
        print(line[:150])
