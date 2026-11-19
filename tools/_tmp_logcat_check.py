import subprocess

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 brain 进程
print("=== brain process ===")
print(sh("ps -A | grep atomicbrain"))

# 检查 logcat 是否正常（最近 20 行，不限过滤器）
print("=== logcat last 20 lines (no filter) ===")
print(sh("logcat -d -t 20"))

# 检查 logcat 中是否有 TAB. 标签
print("=== logcat TAB. search ===")
print(sh("logcat -d | grep -c 'TAB\\.'"))
