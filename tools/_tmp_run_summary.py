import subprocess, time, json, urllib.request, datetime

SERIAL = "4426831000001993"
API = "http://127.0.0.1:8765"

def sh(cmd, t=30):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd],
                       capture_output=True, timeout=t)
    return (r.stdout.decode("utf-8", errors="replace")
            + r.stderr.decode("utf-8", errors="replace"))

def get(path, t=10):
    with urllib.request.urlopen(API + path, timeout=t) as r:
        return json.loads(r.read())

def post(path, data, t=30):
    req = urllib.request.Request(API + path,
        data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.loads(r.read())

# 1. 清 logcat
sh("logcat -c")
print("=== triggering yearly_summary ===", flush=True)

# 2. 触发场景（立即返回）
res = post("/api/scenario/yearly_summary", {"wait_sec": 90}, t=30)
print(json.dumps(res, ensure_ascii=False), flush=True)

# 3. 轮询直到场景结束（running 为空）
deadline = time.time() + 360
while time.time() < deadline:
    try:
        st = get("/api/status", t=5)
    except Exception:
        st = {}
    running = st.get("running") or []
    print(f"[poll] running={running} elapsed={int(time.time()-deadline+360)}s", flush=True)
    if not running:
        break
    time.sleep(5)

# 4. 场景结束后 dump logcat
print("=== rule/rendering logcat ===", flush=True)
r = subprocess.run(["adb", "-s", SERIAL, "logcat", "-d", "-t", "3000"],
                   capture_output=True, timeout=25)
lines = r.stdout.decode("utf-8", errors="replace").split("\n")
keys = ["isrulematch", "mintimeinterval", "10055", "10053", "cardconfig",
        "tpkcardfilter", "sendintent", "dispatchservice", "annual", "monthly",
        "serviceinfo", "suggestionsetting", "bundlefilemanager", "suggestion",
        "widgetcard", "displaycard", "recycleinvalid", "daycount",
        "intentclicktime", "timeability", "entrydataprovider", "sendintenttotcs"]
seen = set()
for line in lines:
    low = line.lower()
    if any(k in low for k in keys):
        if line[:80] not in seen:
            seen.add(line[:80])
            print(line[:180], flush=True)

# 5. 查看卡片库是否更新
try:
    cards = get("/api/cards", t=10).get("cards", {})
    for k in ("yearly_summary", "monthly_summary"):
        if k in cards:
            print(f"[card] {k} ts={cards[k].get('ts')} text={str(cards[k].get('text'))[:60]}", flush=True)
except Exception as e:
    print("card query err:", e, flush=True)

print("=== done ===", flush=True)
