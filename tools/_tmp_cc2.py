import subprocess, sys
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=15, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Try setting atomic switches in ALL namespaces
for ns in ["system", "secure", "global"]:
    for key in ["atomic_switch_item_annual_summary", "atomic_switch_item_monthly_summary",
                 "atomic_switch_sub_group_experience_report", "atomic_switch_item_suggestion_experience_report",
                 "atomic_switch_sub_group_suggestion"]:
        sh(f"settings put {ns} {key} 1")
        v = sh(f"settings get {ns} {key}")
        if v != "null":
            print(f"  [{ns}] {key}={v}")

# 2. Try to trigger TPK download via broadcast
print("\n=== trigger TPK config update ===")
print(sh("am broadcast -a com.transsion.atomicbrain.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService"))

# 3. Check brain debug page buttons for MOCK
print("\n=== brain debug page ===")
sh("am force-stop com.transsion.atomicbrain")
import time; time.sleep(1)
sh("am start -n com.transsion.atomicbrain/.debug.Test")
time.sleep(3)
out = sh("uiautomator dump /sdcard/_dbg.xml && cat /sdcard/_dbg.xml")
import re
# Find all button/resource ids
ids = re.findall(r'resource-id="([^"]+)"', out)
btns = [i for i in ids if i and ('btn' in i.lower() or 'mock' in i.lower() or 'test' in i.lower() or 'skill' in i.lower() or 'intent' in i.lower())]
print("Buttons:", btns[:20])

# 4. Try TEST_SKILL_INTENT broadcast
print("\n=== try skill intent ===")
print(sh("am broadcast -a com.transsion.atomicbrain.TEST_SKILL_INTENT -n com.transsion.atomicbrain/.debug.DebugService --es skill_intent 'transsion.intent.aitips.AITIPS_AnnualSummary'"))
