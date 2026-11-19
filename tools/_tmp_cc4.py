import subprocess, sys, re, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=15, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Full logcat for getImportantCardConfig / getBriefingCardConfig
sh("logcat -c")
# Trigger REQUEST_CONFIG to force a config fetch
sh("am broadcast -a com.transsion.atomicbrain.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService")
time.sleep(5)
print("=== getImportant/Briefing CardConfig ===")
print(sh("logcat -d | grep -E 'getImportantCardConfig|getBriefingCardConfig|CardConfigManager|loadCardConfig|parseCardConfig' | head -20"))

# 2. Look for card config related classes in logcat
print("\n=== card config related ===")
print(sh("logcat -d | grep -E 'CardConfig|cardConfig|card_config' | grep -v 'isIntentSettingValid' | head -20"))

# 3. Check ACSDK for service registration
print("\n=== ACSDK service registration ===")
print(sh("logcat -d | grep 'ACSDK' | head -20"))

# 4. Look at brain debug page - scroll to find MOCK buttons
print("\n=== brain debug page full dump ===")
sh("am force-stop com.transsion.atomicbrain")
time.sleep(1)
sh("am start -n com.transsion.atomicbrain/.debug.Test")
time.sleep(3)
out = sh("uiautomator dump /sdcard/_dbg3.xml && cat /sdcard/_dbg3.xml")
# Get all text content
texts = re.findall(r'text="([^"]+)"', out)
print("All texts:", texts[:30])
# Get all resource-ids
rids = re.findall(r'resource-id="([^"]+)"', out)
print("All rids:", [r for r in rids if r][:30])
