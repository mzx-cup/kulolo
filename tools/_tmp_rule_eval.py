import subprocess

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 查看所有 brain 规则评估日志（更宽范围）
print("=== brain rule evaluation (full) ===")
log = sh("logcat -d | grep -E 'RuleManager|RuleSetting|MinTimeInterval|TimeAbility|IntentClick|10055|10053|annual|AnnualSummary|MonthlyReport|sendIntent|isRuleMatch'")
print(log[:12000])
