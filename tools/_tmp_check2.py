import urllib.request, json, datetime

with urllib.request.urlopen('http://127.0.0.1:8765/api/status', timeout=5) as r:
    s = json.loads(r.read())
print('running:', s.get('running'))

with urllib.request.urlopen('http://127.0.0.1:8765/api/events', timeout=5) as r:
    ev = json.loads(r.read())
events = ev.get('events', [])
print(f'total events: {len(events)}')
for e in events[-10:]:
    tag = e.get('tag', '')
    msg = str(e.get('msg', ''))[:140]
    print(f'  {e.get("t")} [{tag}] {msg}')

with urllib.request.urlopen('http://127.0.0.1:8765/api/cards', timeout=5) as r:
    c = json.loads(r.read()).get('cards', {})
for k in ['monthly_summary', 'yearly_summary']:
    e2 = c.get(k, {})
    ts = e2.get('ts', 0)
    dt = datetime.datetime.fromtimestamp(ts) if ts else 'N/A'
    print(f'{k}: ts={ts} ({dt}) text={e2.get("text","")[:60]}')
