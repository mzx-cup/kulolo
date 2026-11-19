import urllib.request, json, time

def api_get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=5) as r:
        return json.loads(r.read())

# 等场景结束
for i in range(15):
    s = api_get("/api/status")
    running = s.get("running", [])
    print(f"[{(i+1)*15}s] running={running}")
    if not running:
        break
    time.sleep(15)

print("\n=== events (last 20) ===")
ev = api_get("/api/events")
events = ev.get("events", [])
print(f"total: {len(events)}")
for e in events[-20:]:
    print(f"  {e.get('t')} {e.get('tag','')} {str(e.get('msg',''))[:120]}")

print("\n=== cards ===")
cards = api_get("/api/cards")
c = cards.get("cards", {})
for k in ["monthly_summary", "yearly_summary"]:
    entry = c.get(k, {})
    ts = entry.get("ts", 0)
    import datetime
    dt = datetime.datetime.fromtimestamp(ts) if ts else None
    print(f"{k}: ts={ts} ({dt})")
    print(f"  text: {entry.get('text','')[:80]}")
    print(f"  file: {entry.get('file','')}")
