import urllib.request, json, sys
sys.stdout.reconfigure(encoding='utf-8')

try:
    r = urllib.request.urlopen("http://127.0.0.1:8765/api/cards", timeout=10)
    data = json.loads(r.read())
    cards = data.get("cards", {})
    print(f"API cards keys: {list(cards.keys())}")
    print(f"birthday in API: {'birthday' in cards}")
    if "birthday" in cards:
        print(f"birthday: {json.dumps(cards['birthday'], ensure_ascii=False)[:100]}")
except Exception as e:
    print(f"Error: {e}")
