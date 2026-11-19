import urllib.request, json
try:
    with urllib.request.urlopen('http://127.0.0.1:8765/api/events', timeout=5) as r:
        d = json.loads(r.read())
    evts = d.get('events', [])
    print(f'Total events: {len(evts)}')
    for e in evts[-30:]:
        t = e.get('t','')
        tag = e.get('tag','')
        txt = e.get('text','')[:150]
        print(f'{t} | {tag} | {txt}')
except Exception as e:
    print(f'error: {e}')
