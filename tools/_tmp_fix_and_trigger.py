import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 1. 先切回 X6766
import urllib.request
req = urllib.request.Request("http://127.0.0.1:8765/api/device", data=json.dumps({"serial": SERIAL}).encode(), headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=5) as r:
    print("switch device:", json.loads(r.read()))

# 2. 清 brain 触发历史（pm clear 会重置 MinTimeIntervalAbility）
print("=== clear brain ===")
print(sh("pm clear com.transsion.atomicbrain"))

# 3. 等 brain 重启
time.sleep(5)

# 4. 检查 brain 进程
print("=== brain process ===")
print(sh("ps -A | grep atomicbrain"))

# 5. 触发年度总结卡
print("=== trigger yearly_summary ===")
req = urllib.request.Request("http://127.0.0.1:8765/api/scenario/yearly_summary", data=json.dumps({"wait_sec": 120}).encode(), headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=15) as r:
    print(json.loads(r.read()))

# 6. 等待完成
for i in range(20):
    time.sleep(15)
    with urllib.request.urlopen("http://127.0.0.1:8765/api/status", timeout=5) as r:
        s = json.loads(r.read())
    running = s.get("running", [])
    print(f"[{(i+1)*15}s] running={running}")
    if not running:
        break

# 7. 检查结果
print("\n=== cards ===")
with urllib.request.urlopen("http://127.0.0.1:8765/api/cards", timeout=5) as r:
    d = json.loads(r.read())
    c = d.get("cards", {})
    for k in ["monthly_summary", "yearly_summary"]:
        entry = c.get(k, {})
        print(f"{k}: ts={entry.get('ts',0)} text={entry.get('text','')[:60]}")
