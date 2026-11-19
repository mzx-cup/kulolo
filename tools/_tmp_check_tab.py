import subprocess, re, sys
sys.stdout.reconfigure(encoding='utf-8')
SERIAL = "1647125633004405"

def adb(*args):
    r = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=30)
    return r.stdout.decode('utf-8', errors='replace')

# Tap the important day tab
adb("shell", "input", "tap", "666", "528")
import time; time.sleep(2)

# Dump UI
adb("shell", "uiautomator", "dump", "/sdcard/ui5.xml")
time.sleep(1)
xml = adb("shell", "cat", "/sdcard/ui5.xml")

# Check if we're on important day form
has_start_time = "start_row" in xml
has_end_time = "end_row" in xml
has_date = "date" in xml.lower() and "lil_title" in xml
has_edit = "EditText" in xml

# Find all lil_title texts
titles = re.findall(r'text="([^"]*)"[^>]*resource-id="com.transsion.calendar:id/lil_title"', xml)
print(f"start_row present: {has_start_time}")
print(f"end_row present: {has_end_time}")
print(f"has EditText: {has_edit}")
print(f"lil_title texts: {titles}")

# Find EditText hints
hints = re.findall(r'hint="([^"]*)"[^>]*/>', xml)
print(f"EditText hints: {hints}")
