import urllib.request, json
try:
    with urllib.request.urlopen('http://127.0.0.1:8765/api/status', timeout=5) as r:
        d = json.loads(r.read())
        print(f'running={d.get("running",[])} scenario={d.get("scenario","")} ok={d.get("ok")}')
except Exception as e:
    print(f'status timeout: {e}')
