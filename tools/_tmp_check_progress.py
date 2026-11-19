import urllib.request, json, time

def api_get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:8765{path}", timeout=5) as r:
        return json.loads(r.read())

# 查看事件
ev = api_get("/api/events")
events = ev.get("events", [])
print(f"total events: {len(events)}")
for e in events[-25:]:
    print(f"  {e.get('t')} {e.get('tag','')} {str(e.get('msg',''))[:130]}")

# 查看状态
s = api_get("/api/status")
print(f"\nrunning: {s.get('running')}")

# 查看卡片
c = api_get("/api/cards").get("cards", {})
for k in ["monthly_summary", "yearly_summary"]:
    entry = c.get(k, {})
    import datetime
    ts = entry.get("ts", 0)
    dt = datetime.datetime.fromtimestamp(ts) if ts else None
    print(f"{k}: ts={ts} ({dt}) text={entry.get('text','')[:60]}")
