import subprocess

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 看 brain 相关的所有日志
print("=== brain logs (last 300 lines) ===")
log = sh("logcat -d -t 300 | grep -i -E 'atomicbrain|TAB\.|RuleManager|RuleSetting|Ability|sendIntent|parseRule|10055|10053|annual|summary'")
print(log[:8000])
