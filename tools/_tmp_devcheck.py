import urllib.request, json
with urllib.request.urlopen('http://127.0.0.1:8765/api/status', timeout=5) as r:
    data = json.loads(r.read())
print(f'serial={data.get("serial")} connected={data.get("connected")} model={data.get("model")} running={data.get("running")}')
