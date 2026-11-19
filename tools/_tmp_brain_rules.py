import subprocess, time

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 查看 brain 规则评估日志（最近 200 行）
print("=== brain rule evaluation ===")
log = sh("logcat -d -t 200 | grep -E 'RuleSetting|RuleManager|MinTimeInterval|TimeAbility|IntentClick|Ability.*isAbilityMatch|sendIntent|parseRule|annual|summary|10055|10053'")
print(log[:5000])
