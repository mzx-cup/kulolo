import subprocess, time, json, urllib.request

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 1. 恢复真实时间
print("=== restore real time ===")
import time as t
real_ms = int(t.time() * 1000)
print(sh(f"cmd alarm set-time {real_ms}"))
time.sleep(2)
print(sh("date"))

# 2. 检查设备时间
print("\n=== device time ===")
print(sh("date"))
