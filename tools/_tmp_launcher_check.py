import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 清 logcat
sh("logcat -c")

# 检查 launcher 的 TPK 服务信息
print("=== TpkWidgetServiceCardProvider ===")
print(sh("dumpsys activity provider com.transsion.launcher3 2>/dev/null | grep -i 'tpk\\|serviceinfo\\|widget\\|card'"))

# 检查 launcher 的 SuggestionServiceCardManager
print("=== SuggestionServiceCardManager ===")
print(sh("dumpsys activity service com.transsion.launcher3 2>/dev/null | grep -i 'suggestion\\|card\\|display'"))

# 触发 launcher 刷新智慧建议
print("=== refresh suggestion ===")
sh("am broadcast -a com.transsion.launcher3.action.REFRESH_SUGGESTION")
time.sleep(3)

# 查看 logcat 中 launcher 相关
print("=== launcher logs ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "300"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["tpk", "serviceinfo", "widget", "card", "suggestion", "display", "filter", "update", "summary", "annual", "monthly"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low and "bluetooth" not in low and "battery" not in low and "network" not in low:
            print(line[:160])
