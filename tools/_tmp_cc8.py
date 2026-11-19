import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# Root cause: getSuggestionSettings returns groupList=[] empty.
# Check where settingsDefinition comes from (cloud getSettingsConfig)
sh("logcat -c")
sh("am force-stop com.transsion.atomiccore")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(3)
sh("am force-stop com.transsion.launcher3")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(8)

print("=== getSettingsConfig / settings version / groupList ===")
out = sh("logcat -d | grep -iE 'getSettingsConfig|settingsConfig|SettingsDefinition|settingsDefinition|groupList|settingsVersion|settings version' | head -40")
print(out if out else "(none)")

print("\n=== TCS settings manager load ===")
out = sh("logcat -d | grep -iE 'TACS-SettingsManager|SettingsManager|getSuggestionSettingsGroup' | head -30")
print(out if out else "(none)")
