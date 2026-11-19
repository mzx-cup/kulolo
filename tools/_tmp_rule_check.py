import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清 logcat
sh("logcat -c")

# 先设时间到年度总结触发日（12月25日 08:59）
print("=== set time to trigger ===")
print(sh("settings put global auto_time 0"))
print(sh("date 122508592026.00"))

# 等 brain 感知时间变化
time.sleep(5)

# 查看 brain 规则日志
print("=== brain rule logs ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "500"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["rule", "memrule", "card_ctr", "filter", "ability", "sendintent", "aitips", "summary", "annual", "monthly", "dispatch", "intent", "widget", "serviceinfo", "tpk", "suggestion"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low and "bluetooth" not in low and "battery" not in low:
            print(line[:160])

# 恢复真实时间
print("=== restore time ===")
print(sh("date 111910382026.00"))
print(sh("settings put global auto_time 1"))
