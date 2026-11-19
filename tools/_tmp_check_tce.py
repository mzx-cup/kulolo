import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 TceService 进程
print("=== TceService process ===")
print(sh("ps -A | grep -i 'tranradio\\|tce\\|atomiccore\\|atomicbrain'"))

# 检查 tranradionet 的 service 组件
print("=== tranradionet components ===")
print(sh("dumpsys package com.transsion.tranradionet | grep -A3 'Service'"))

# 检查 brain 的 TPK 下载日志
print("=== logcat TPK download ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "500"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["tpk", "tce", "download", "widget_service", "serviceinfo", "gettpk", "getwidget"]):
        if "sensor" not in low and "wifi" not in low:
            print(line[:160])

# 尝试直接启动 TceService
print("=== start TceService ===")
print(sh("am startservice -n com.transsion.tranradionet/.tce.TceService"))
time.sleep(3)

# 检查 TPK 缓存目录
print("=== tpk cache ===")
print(sh("ls -la /data/user_de/0/com.transsion.atomiccore/files/tpk_package/ 2>/dev/null"))
print(sh("ls -la /data/data/com.transsion.atomiccore/files/tpk_package/ 2>/dev/null"))
