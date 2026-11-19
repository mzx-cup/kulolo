import subprocess, time, json, urllib.request

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 1. 先停掉正在跑的场景
print("=== stop scenario ===")
try:
    req = urllib.request.Request("http://127.0.0.1:8765/api/scenario/stop", data=b"{}", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        print(json.loads(r.read()))
except Exception as e:
    print(f"stop failed: {e}")

# 2. 发送 INIT 给 brain DebugService（触发规则重新下载）
print("\n=== send INIT to brain ===")
print(sh("am broadcast -a android.intent.action.INIT -n com.transsion.atomicbrain/.debug.DebugService"))

# 3. 发送 REQUEST_CONFIG
print("\n=== send REQUEST_CONFIG ===")
print(sh("am broadcast -a android.intent.action.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService"))

# 4. 等待
time.sleep(5)

# 5. 检查 logcat 中是否有规则下载日志
print("\n=== logcat rule download ===")
log = sh("logcat -d -t 100 | grep -i -E 'RuleSetting|RuleManager|parseRule|parseInner|download|update.*rule|inner_rule|10055|10053'")
print(log[:5000])

# 6. 检查 brain 进程
print("\n=== brain process ===")
print(sh("ps -A | grep atomicbrain"))
