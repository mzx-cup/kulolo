import urllib.request, json

BASE = "http://127.0.0.1:8765"

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())

# 获取所有事件，打印有文本内容的
ev = get("/api/events?since=0")
events = ev.get("events", [])
print(f"total events: {len(events)}")
for i, e in enumerate(events):
    t = e.get("t", "")
    tag = e.get("tag", "")
    text = e.get("text", "") or ""
    ok = e.get("ok", "")
    if text or ok or t in ("card", "error", "shot"):
        print(f"  [{i}] [{t}] tag={tag} ok={ok} text={text[:120]}")
