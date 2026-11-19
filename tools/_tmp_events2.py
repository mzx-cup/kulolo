import urllib.request, json
try:
    with urllib.request.urlopen('http://127.0.0.1:8765/api/events', timeout=5) as r:
        d = json.loads(r.read())
    evts = d.get('events', [])
    print(f'Total events: {len(evts)}')
    for e in evts[-30:]:
        print(json.dumps(e, ensure_ascii=False)[:200])
except Exception as e:
    print(f'error: {e}')
