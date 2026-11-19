import urllib.request, json

# Switch to LK7K device
data = json.dumps({"serial": "1647125633004405"}).encode()
req = urllib.request.Request('http://127.0.0.1:8765/api/device', data=data, headers={'Content-Type': 'application/json'}, method='POST')
with urllib.request.urlopen(req, timeout=5) as r:
    print(r.read().decode())

# Verify
with urllib.request.urlopen('http://127.0.0.1:8765/api/status', timeout=5) as r:
    data = json.loads(r.read())
print(f'serial={data.get("serial")} connected={data.get("connected")} model={data.get("model")}')
