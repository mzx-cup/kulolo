import subprocess, time, json, urllib.request

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 1. 发送 DAY_COLLECT 和 HOUR_COLLECT
for action in ["DAY_COLLECT", "HOUR_COLLECT", "TRAIN_MODEL"]:
    print(f"=== send {action} ===")
    print(sh(f"am broadcast -a android.intent.action.{action} -n com.transsion.atomicbrain/.debug.DebugService"))

time.sleep(3)

# 2. 检查 logcat 中 brain 的所有 TAB. 日志
print("\n=== brain TAB. logs ===")
log = sh("logcat -d | grep 'TAB\\.' | tail -50")
print(log[:8000])

# 3. 检查场景状态
print("\n=== scenario status ===")
try:
    with urllib.request.urlopen("http://127.0.0.1:8765/api/status", timeout=5) as r:
        s = json.loads(r.read())
    print(f"running: {s.get('running')}")
except Exception as e:
    print(f"error: {e}")
