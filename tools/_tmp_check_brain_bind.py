import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 brain/core 进程
print("=== processes ===")
print(sh("ps -A | grep -E 'atomic|tranradio|tce'"))

# 检查 brain 是否绑定 TceService
print("=== brain bindings ===")
print(sh("dumpsys activity services com.transsion.atomicbrain | grep -i 'tce\\|tranradio\\|bind'"))

# 检查 brain 版本
print("=== brain version ===")
print(sh("dumpsys package com.transsion.atomicbrain | grep versionName"))

# 检查 core 版本
print("=== core version ===")
print(sh("dumpsys package com.transsion.atomiccore | grep versionName"))

# 检查 TceService 是否被任何进程绑定
print("=== TceService bindings ===")
print(sh("dumpsys activity services com.transsion.tranradionet | grep -A5 'TceService'"))

# 尝试通过 brain 的 REQUEST_CONFIG 拉取云端配置（带 summary 参数）
print("=== REQUEST_CONFIG with summary ===")
sh("logcat -c")
print(sh("am startservice -a brain.intent.action.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService --es type summary"))
time.sleep(5)

r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "200"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["summary", "requestconfig", "config", "download", "tpk", "rule", "update"]):
        if "sensor" not in low and "wifi" not in low and "cwb" not in low:
            print(line[:160])
