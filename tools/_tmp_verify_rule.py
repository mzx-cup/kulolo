import subprocess, time

SERIAL = "4426831000001993"

def sh(cmd, t=30):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd],
                       capture_output=True, timeout=t)
    return (r.stdout.decode("utf-8", errors="replace")
            + r.stderr.decode("utf-8", errors="replace"))

def dump_log(tag_filter):
    r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "400"],
                       capture_output=True, timeout=15)
    for line in r.stdout.decode("utf-8", errors="replace").split("\n"):
        low = line.lower()
        if any(k in low for k in tag_filter):
            print(line[:170])

# 1. 清 logcat
sh("logcat -c")

# 2. 设时间到 2036-12-25 08:59（年度总结触发日，+10年跳过冷却）
print("=== set time 2036-12-25 08:59 ===")
sh("settings put global auto_time 0")
import datetime
dt = datetime.datetime(2036, 12, 25, 8, 59, 0)
epoch_ms = int(dt.timestamp() * 1000)
print(sh(f"cmd alarm set-time {epoch_ms}"))
time.sleep(2)
print("current:", sh("date").strip())

# 3. 发 INIT 广播激活规则引擎
print("=== INIT broadcast ===")
print(sh("am broadcast -a com.transsion.atomicbrain.debug.ACTION_INIT -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(8)

# 4. 看 logcat 里总结卡规则评估结果
print("=== rule logs ===")
dump_log(["isrulematch", "min time", "mintimeinterval", "10055", "10053",
          "cardconfig", "tpkcardfilter", "sendintent", "dispatchservice",
          "annual", "monthly", "serviceinfo", "suggestionsetting"])

# 5. 恢复真实时间
print("=== restore time ===")
real_epoch = int(datetime.datetime.now().timestamp() * 1000)
print(sh(f"cmd alarm set-time {real_epoch}"))
sh("settings put global auto_time 1")
print("restored:", sh("date").strip())
