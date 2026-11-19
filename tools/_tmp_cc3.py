import subprocess, sys, re, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=15, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. Clear logcat, then check brain debug page dump for buttons
sh("logcat -c")
sh("am force-stop com.transsion.atomicbrain")
time.sleep(1)
sh("am start -n com.transsion.atomicbrain/.debug.Test")
time.sleep(4)
out = sh("uiautomator dump /sdcard/_dbg2.xml && cat /sdcard/_dbg2.xml")
# Extract all clickable elements with text
nodes = re.findall(r'<node[^>]*?text="([^"]*)"[^>]*?resource-id="([^"]*)"[^>]*?clickable="true"', out)
for text, rid in nodes:
    print(f"  [{rid}] {text}")

# 2. Look at logcat for TpkConfig entries (all cards, not just AnnualSummary)
print("\n=== logcat TpkConfig ===")
print(sh("logcat -d | grep 'TpkConfig' | tail -15"))

# 3. Look at CardConfig lines
print("\n=== logcat CardConfig ===")
print(sh("logcat -d | grep 'CardConfig' | tail -15"))

# 4. Look at TpkCardFilter lines
print("\n=== logcat TpkCardFilter ===")
print(sh("logcat -d | grep 'TpkCardFilter' | tail -15"))
