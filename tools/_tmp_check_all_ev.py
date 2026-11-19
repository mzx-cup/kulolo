import json, sys
sys.stdout.reconfigure(encoding='utf-8')
import urllib.request

r = urllib.request.urlopen('http://127.0.0.1:8765/api/events', timeout=10)
data = json.loads(r.read())
events = data.get('events', [])
print(f"Total events: {len(events)}")
for e in events:
    t = e.get('t', '')
    msg = e.get('msg', e.get('tag', e.get('text', '')))
    ts = e.get('ts', '')
    print(f"  [{ts}] {t}: {str(msg)[:120]}")
