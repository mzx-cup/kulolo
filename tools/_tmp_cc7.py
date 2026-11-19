import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Restart atomiccore to make settings switch take effect (fix isAtomicSettingValid=false)
core_pid = sh("pidof com.transsion.atomiccore")
print("core pid before:", core_pid)
sh("am force-stop com.transsion.atomiccore")
time.sleep(2)
# Relaunch core via launcher's getSuggestionSettings (it'll be re-bound)
sh("input keyevent KEYCODE_HOME")
time.sleep(3)
core_pid2 = sh("pidof com.transsion.atomiccore")
print("core pid after:", core_pid2)

# 2. Capture getSuggestionSettings full return to see if AnnualSummary is included
sh("logcat -c")
sh("am force-stop com.transsion.launcher3")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(6)
print("\n=== getSuggestionSettings call + AnnualSummary check ===")
out = sh("logcat -d | grep -E 'getSuggestionSettings|argSuggestionSettings|AnnualSummary|annual_summary|AITIPS_Annual' | head -30")
print(out if out else "(none)")

# 3. Dump the actual settings JSON returned by TACS
print("\n=== suggestion settings content ===")
out = sh("logcat -d | grep -iE 'suggestionSettings|SuggestionSetting|getSuggestionSetting' | head -40")
print(out if out else "(none)")
