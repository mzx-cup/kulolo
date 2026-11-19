import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清 logcat
sh("logcat -c")

# 触发 INIT（初始化，可能强制重新拉取配置）
print("=== INIT ===")
print(sh("am startservice -a brain.intent.action.INIT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(3)

# 触发 HOUR_COLLECT（小时采集，可能触发规则更新）
print("=== HOUR_COLLECT ===")
print(sh("am startservice -a brain.intent.action.HOUR_COLLECT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(3)

# 触发 DAY_COLLECT（日采集，可能触发 TPK 下载）
print("=== DAY_COLLECT ===")
print(sh("am startservice -a brain.intent.action.DAY_COLLECT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(5)

# 查看 logcat
print("=== logcat ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "300"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["summary", "annual", "monthly", "tpk", "download", "rule", "config", "update", "intent", "dispatch", "sendintent", "aitips", "widget", "serviceinfo"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low and "bluetooth" not in low:
            print(line[:160])
