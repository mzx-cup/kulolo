import subprocess, sys, json, os, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Historical card gallery entries for summary cards
cards_json = os.path.join(os.environ.get("APPDATA", ""), "phone-remote", "cards.json")
print("cards.json path:", cards_json)
if os.path.exists(cards_json):
    with open(cards_json, "r", encoding="utf-8") as f:
        data = json.load(f)
    cards = data.get("cards", data if isinstance(data, dict) else {})
    for k, v in cards.items():
        if "summary" in k.lower():
            print(f"  [{k}] -> {json.dumps(v, ensure_ascii=False)}")
else:
    print("  (cards.json not found)")

# 2. Launcher version + CardConfig source candidates
print("\n=== launcher version ===")
print(sh("dumpsys package com.transsion.launcher3 | grep -iE 'versionName|versionCode' | head -3"))

# 3. Look for launcher card config files (system/product/vendor)
print("\n=== launcher config files ===")
print(sh("find /system /product /vendor /system_ext -iname '*card*config*' -o -iname '*cardconfig*' 2>/dev/null | head -20"))
print(sh("ls /system/etc/*.xml 2>/dev/null | head -30"))
