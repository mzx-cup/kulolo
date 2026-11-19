import subprocess, re, sys, urllib.request, json
sys.stdout.reconfigure(encoding='utf-8')
SERIAL = "1647125633004405"

def adb(*args):
    r = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=30)
    return r.stdout.decode('utf-8', errors='replace')

# Check focus
focus = adb("shell", "dumpsys", "window", "|", "grep", "mCurrentFocus")
print(f"Focus: {focus.strip()}")

# Dump UI
adb("shell", "uiautomator", "dump", "/sdcard/ui7.xml")
import time; time.sleep(1)
xml = adb("shell", "cat", "/sdcard/ui7.xml")

# Find all text values
texts = re.findall(r'text="([^"]{1,50})"', xml)
print(f"UI texts ({len(texts)}):")
for t in texts[:20]:
    if t.strip():
        print(f"  '{t}'")

# Try to get scenario status
try:
    r = urllib.request.urlopen("http://127.0.0.1:8765/api/status", timeout=10)
    status = json.loads(r.read())
    print(f"\nScenario running: {status.get('run', {}).get('running')}")
    print(f"Result: {status.get('run', {}).get('result')}")
    print(f"Error: {status.get('run', {}).get('error')}")
except Exception as e:
    print(f"\nStatus error: {e}")
