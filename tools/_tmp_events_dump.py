import urllib.request, json

BASE = "http://127.0.0.1:8765"

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())

s = get("/api/status")
print(f"serial: {s.get('serial')}")
print(f"running: {s.get('running')}")

ev = get("/api/events?since=0")
events = ev.get("events", [])
print(f"\n=== {len(events)} events ===")
for i, e in enumerate(events):
    t = e.get("t", "")
    tag = e.get("tag", "")
    text = str(e.get("text", ""))[:150] if e.get("text") else ""
    ok = e.get("ok", "")
    print(f"  [{i}] [{t}] tag={tag} ok={ok} text={text}")
