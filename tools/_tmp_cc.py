import subprocess, sys
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=15, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. All settings with annual/summary/card
for ns in ["system", "secure", "global"]:
    out = sh(f"settings list {ns}")
    for line in out.splitlines():
        low = line.lower()
        if any(k in low for k in ["annual", "summary", "card_config", "intent_setting", "cardfilter"]):
            print(f"[{ns}] {line}")

# 2. Brain files
print("\n=== brain files ===")
print(sh("ls -la /data/user_de/0/com.transsion.atomicbrain/files/ 2>/dev/null | head -25"))

# 3. Brain inner_rule
print("\n=== brain inner_rule ===")
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/ 2>/dev/null"))

# 4. Check TpkConfig enableStatus for other working cards vs AnnualSummary
print("\n=== logcat CardConfig lines ===")
print(sh("logcat -d -s CardConfig 2>/dev/null | tail -20"))
