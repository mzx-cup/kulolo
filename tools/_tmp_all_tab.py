import subprocess

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 查看所有 TAB. 日志（不过滤）
print("=== all TAB. logs ===")
log = sh("logcat -d | grep 'TAB\\.' | tail -80")
print(log[:15000])
