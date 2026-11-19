import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清 logcat
sh("logcat -c")

# 用 cmd alarm set-time 设时间（场景代码用的方法）
print("=== set time ===")
print(sh("settings put global auto_time 0"))
# 2026-12-25 08:59:00 → epoch
import datetime
dt = datetime.datetime(2026, 12, 25, 8, 59, 0)
epoch_ms = int(dt.timestamp() * 1000)
print(f"target epoch_ms: {epoch_ms}")
print(sh(f"cmd alarm set-time {epoch_ms}"))

time.sleep(3)

# 查看时间
print("=== current time ===")
print(sh("date"))

# 触发 DAY_COLLECT 让 brain 感知时间变化
print("=== DAY_COLLECT ===")
print(sh("am startservice -a brain.intent.action.DAY_COLLECT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(5)

# 查看 logcat 中规则相关
print("=== rule logs ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "500"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["rule", "memrule", "card_ctr", "filter", "ability", "sendintent", "aitips", "summary", "annual", "monthly", "dispatch", "intent", "widget", "serviceinfo", "tpk", "suggestion", "card"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low and "bluetooth" not in low and "battery" not in low and "water" not in low:
            print(line[:160])

# 恢复真实时间
print("=== restore time ===")
real_epoch = int(datetime.datetime.now().timestamp() * 1000)
print(sh(f"cmd alarm set-time {real_epoch}"))
print(sh("settings put global auto_time 1"))
