import urllib.request, json, time, subprocess

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

def api_post(path, data=None):
    req = urllib.request.Request(f"http://127.0.0.1:8765{path}", data=json.dumps(data or {}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def api_get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=5) as r:
        return json.loads(r.read())

# 确认设备语言
print("=== locale ===")
print(sh("getprop persist.sys.locale"))

# 触发年度总结卡
print("\n=== trigger yearly_summary ===")
result = api_post("/api/scenario/yearly_summary", {"wait_sec": 120})
print(result)

# 等待完成
for i in range(20):
    time.sleep(15)
    s = api_get("/api/status")
    running = s.get("running", [])
    print(f"[{(i+1)*15}s] running={running}")
    if not running:
        break

# 检查结果
print("\n=== events ===")
ev = api_get("/api/events")
events = ev.get("events", [])
for e in events[-15:]:
    print(f"  {e.get('t')} {e.get('tag','')} {str(e.get('msg',''))[:120]}")

# 检查卡片
print("\n=== cards ===")
cards = api_get("/api/cards")
c = cards.get("cards", {}).get("yearly_summary", {})
print(f"yearly_summary: {json.dumps(c, ensure_ascii=False)[:200]}")
