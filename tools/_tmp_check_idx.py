import json, os, sys
sys.stdout.reconfigure(encoding='utf-8')
idx_path = r"D:\Users\admin\AppData\Roaming\phone-remote\cards.json"
with open(idx_path, encoding='utf-8') as f:
    idx = json.load(f)
for k, v in idx.items():
    if 'birthday' in k:
        print(f"{k}: ts={v.get('ts')} file={v.get('file','')} text={v.get('text','')[:60]}")
# also check the png files
cards_dir = r"D:\Users\admin\AppData\Roaming\phone-remote\cards"
for fn in os.listdir(cards_dir):
    if 'birthday' in fn:
        p = os.path.join(cards_dir, fn)
        sz = os.path.getsize(p)
        mt = os.path.getmtime(p)
        import datetime
        ts = datetime.datetime.fromtimestamp(mt).strftime('%H:%M:%S')
        print(f"  FILE {fn}: {sz} bytes, modified {ts}")
