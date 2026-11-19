import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 brain debug 服务是否存在
print("=== brain debug service ===")
print(sh("cmd package query-services --brief -a brain.intent.action.DISPATCH_EVENT"))

# 检查 TPK 服务
print("=== TPK service ===")
print(sh("cmd package query-services --brief -a core.intent.action.DISPATCH_EVENT"))

# 查看 brain 日志中总结卡相关
print("=== logcat summary ===")
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "200"], capture_output=True, timeout=15)
log = r.stdout.decode("utf-8", errors="replace")
for line in log.split("\n"):
    low = line.lower()
    if any(k in low for k in ["summary", "annual", "monthly", "yearly", "report", "总结"]):
        print(line[:150])

# 检查 intent 是否有总结卡
print("=== intent list ===")
print(sh("dumpsys package com.transsion.atomicbrain | grep -i 'summary\\|annual\\|monthly\\|report'"))
