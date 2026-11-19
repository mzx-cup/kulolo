import subprocess, re, sys
sys.stdout.reconfigure(encoding='utf-8')
SERIAL = "1647125633004405"

def adb(*args):
    r = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=30)
    return r.stdout.decode('utf-8', errors='replace')

# Check focus
focus = adb("shell", "dumpsys", "window", "|", "grep", "mCurrentFocus")
print(f"Focus: {focus.strip()}")

# Dump UI
adb("shell", "uiautomator", "dump", "/sdcard/ui6.xml")
import time; time.sleep(1)
xml = adb("shell", "cat", "/sdcard/ui6.xml")

# Find all text values
texts = re.findall(r'text="([^"]{1,50})"', xml)
print(f"UI texts ({len(texts)}):")
for t in texts[:30]:
    if t.strip():
        print(f"  '{t}'")

# Check if scenario is still running
import urllib.request, json
try:
    r = urllib.request.urlopen("http://127.0.0.1:8765/api/status", timeout=5)
    status = json.loads(r.read())
    print(f"\nScenario running: {status.get('run', {}).get('running')}")
    print(f"Result: {status.get('run', {}).get('result')}")
    print(f"Error: {status.get('run', {}).get('error')}")
except Exception as e:
    print(f"Status error: {e}")
