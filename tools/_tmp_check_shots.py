import json, sys
sys.stdout.reconfigure(encoding='utf-8')
import urllib.request

r = urllib.request.urlopen('http://127.0.0.1:8765/api/events', timeout=10)
data = json.loads(r.read())
events = data.get('events', [])
print(f"Total events: {len(events)}")

# Find all shot events
shots = [e for e in events if e.get('t') == 'shot']
print(f"\nShot events: {len(shots)}")
for s in shots:
    tag = s.get('tag', '')
    ts = s.get('ts', '')
    has_b64 = bool(s.get('png_b64'))
    print(f"  [{ts}] tag={tag} has_png={has_b64}")

# Find lockscreen-related logs
lock_logs = [e for e in events if e.get('t') == 'log' and '锁屏' in str(e.get('msg', ''))]
print(f"\nLockscreen logs: {len(lock_logs)}")
for l in lock_logs:
    print(f"  [{l.get('ts')}] {str(l.get('msg', ''))[:120]}")
