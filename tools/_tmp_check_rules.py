import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 root
print("=== root check ===")
print(sh("id"))

# 检查 brain 规则目录
print("=== brain inner_rule ===")
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/ 2>/dev/null || echo 'no access'"))

# 检查总结卡规则
print("=== summary rule ===")
print(sh("cat /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/AITIPS_SUMMARY.json 2>/dev/null || echo 'not found'"))
print(sh("cat /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/AITIPS_ANNUAL_SUMMARY.json 2>/dev/null || echo 'not found'"))
print(sh("cat /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/AITIPS_MONTHLY_SUMMARY.json 2>/dev/null || echo 'not found'"))

# 检查所有规则文件名
print("=== all rules ===")
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/files/inner_rule/ 2>/dev/null"))

# 检查卡片素材目录
print("=== card assets ===")
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/files/cards/ 2>/dev/null"))
