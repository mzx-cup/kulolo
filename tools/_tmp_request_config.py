import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清空 logcat 便于观察
sh("logcat -c")

# 1. 触发 REQUEST_CONFIG - 强制 brain 拉取云端配置
print("=== REQUEST_CONFIG ===")
print(sh("am startservice -a brain.intent.action.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(5)

# 2. 触发 DAY_COLLECT - 日数据采集
print("=== DAY_COLLECT ===")
print(sh("am startservice -a brain.intent.action.DAY_COLLECT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(5)

# 3. 触发 INIT
print("=== INIT ===")
print(sh("am startservice -a brain.intent.action.INIT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(5)

# 查看 logcat 中与总结卡/配置相关
print("=== logcat config/summary ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "300"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["requestconfig", "config", "summary", "annual", "monthly", "yearly", "rule", "inner_rule", "intent_def", "update", "download", "cloud"]):
        if "sensor" not in low and "wifi" not in low and "battery" not in low:
            print(line[:160])
