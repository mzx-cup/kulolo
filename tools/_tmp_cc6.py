import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Try run-as launcher (system app usually not debuggable, but try)
print("=== run-as launcher ===")
print(sh("run-as com.transsion.launcher3 ls /data/user/0/com.transsion.launcher3/shared_prefs/ 2>&1 | head -20"))

# 2. Check if launcher is debuggable
print("\n=== launcher debuggable ===")
print(sh("dumpsys package com.transsion.launcher3 | grep -iE 'debuggable|flags=' | head -5"))

# 3. Restart launcher with logcat, capture CardConfig init
sh("logcat -c")
sh("am force-stop com.transsion.launcher3")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(5)
print("\n=== launcher startup CardConfig/IntentConfig logs ===")
out = sh("logcat -d | grep -iE 'CardConfig|IntentConfig|card_config|intent_config|getIntentData|IntentDefinition|CardSetting|cardSetting' | head -40")
print(out if out else "(none)")

# 4. Look for what loads intent definitions into launcher
print("\n=== launcher intent def loading ===")
out = sh("logcat -d | grep -iE 'launcher3|SuggestionService|TpkWidget|ServiceCard' | grep -iE 'intent|config|setting|load|register' | head -40")
print(out if out else "(none)")
