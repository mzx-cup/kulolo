import json, sys, os, glob
sys.stdout.reconfigure(encoding='utf-8')
# Read session events from the service state
import glob
state = r"D:\Users\admin\AppData\Roaming\phone-remote"
# Try to find event logs
for f in glob.glob(os.path.join(state, "*.json")):
    if "event" in f.lower() or "session" in f.lower():
        print(f"Found: {f}")

# Also check logs dir
for f in glob.glob(os.path.join(state, "logs", "*")):
    print(f"Log: {f}")

import os
# Check recent log files
for f in sorted(glob.glob(os.path.join(state, "**", "*.log"), recursive=True), key=os.path.getmtime)[-3:]:
    print(f"\n=== {f} (modified {os.path.getmtime(f)}) ===")
    with open(f, encoding='utf-8', errors='replace') as fh:
        lines = fh.readlines()
        for line in lines[-30:]:
            print(line.rstrip())
