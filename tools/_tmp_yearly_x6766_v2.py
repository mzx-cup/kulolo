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

# 显式切到 X6766
print("=== switch to X6766 (4426831000001993) ===")
r = post("/api/device", {"serial": "4426831000001993"})
print("switch:", r)
s = get("/api/status")
print(f"serial now: {s.get('serial')}")

# 发 INIT 广播
print("\n=== send INIT broadcast ===")
import subprocess
subprocess.run(["adb", "-s", "4426831000001993", "shell",
    "am broadcast -a com.transsion.atomicbrain.debug.ACTION_INIT -n com.transsion.atomicbrain/.debug.DebugService"],
    capture_output=True, text=True)
time.sleep(3)

# 触发年度总结
print("=== trigger yearly_summary ===")
r = post("/api/scenario/yearly_summary", {"wait_sec": 120})
print("started:", r.get("started"), "serial:", r.get("serial"))

# 等待并轮询
for i in range(45):
    time.sleep(15)
    try:
        s = get("/api/status")
        running = s.get("running", [])
        print(f"[{(i+1)*15}s] running={running}")
        if not running:
            break
    except Exception as e:
        print(f"[{(i+1)*15}s] status error: {e}")

# 获取事件（打印全部事件详情）
try:
    ev = get("/api/events?since=0")
    events = ev.get("events", [])
    print(f"\n=== {len(events)} events ===")
    for i, e in enumerate(events):
        t = e.get("t", "")
        tag = e.get("tag", "")
        text = str(e.get("text", ""))[:150] if e.get("text") else ""
        ok = e.get("ok", "")
        err = str(e.get("error", ""))[:150] if e.get("error") else ""
        if text or ok or err or t in ("card", "error", "shot"):
            print(f"  [{i}] [{t}] tag={tag} ok={ok} text={text} err={err}")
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
