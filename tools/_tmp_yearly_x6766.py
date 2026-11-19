import urllib.request, json, time

BASE = "http://127.0.0.1:8765"

def post(path, data=None):
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(BASE + path, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())

# 切换到 X6766
print("=== switch to X6766 ===")
r = post("/api/device", {"serial": "4426831000001993"})
print("device switch:", r)

# 确认设备
s = get("/api/status")
print(f"current serial: {s.get('serial')}, running: {s.get('running')}")

# 触发年度总结
print("\n=== trigger yearly_summary ===")
r = post("/api/scenario/yearly_summary", {"wait_sec": 120})
print("started:", r.get("started"), "serial:", r.get("serial"))

# 等待并轮询
for i in range(40):
    time.sleep(15)
    try:
        s = get("/api/status")
        running = s.get("running", [])
        print(f"[{(i+1)*15}s] running={running}")
        if not running:
            break
    except Exception as e:
        print(f"[{(i+1)*15}s] status error: {e}")

# 获取事件（只看关键事件）
try:
    ev = get("/api/events?since=0")
    events = ev.get("events", [])
    print(f"\n=== {len(events)} events (last 30) ===")
    for e in events[-30:]:
        t = e.get("t", "")
        tag = e.get("tag", "")
        text = str(e.get("text", ""))[:80] if e.get("text") else ""
        ok = e.get("ok", "")
        print(f"  [{t}] {tag} ok={ok} {text}")
except Exception as e:
    print(f"events error: {e}")

# 检查卡片
try:
    cards = get("/api/cards")
    c = cards.get("cards", {}).get("yearly_summary", {})
    print(f"\n=== yearly_summary card ===")
    print(f"  ts: {c.get('ts')}")
    print(f"  text: {str(c.get('text', ''))[:100]}")
except Exception as e:
    print(f"cards error: {e}")
