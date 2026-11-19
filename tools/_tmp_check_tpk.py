import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 TPK 服务（TceService / tranradionet）
print("=== tranradionet package ===")
print(sh("pm list packages | grep tranradio"))

print("=== TceService ===")
print(sh("cmd package query-services --brief -a com.transsion.tranradionet.action.TCE_SERVICE"))

# 检查 atomiccore（TPK 运行时）
print("=== atomiccore ===")
print(sh("pm list packages | grep atomiccore"))

print("=== atomiccore services ===")
print(sh("cmd package query-services --brief com.transsion.atomiccore"))

# 检查 TPK 缓存目录
print("=== tpk_package ===")
print(sh("ls /data/user_de/0/com.transsion.atomiccore/files/tpk_package/ 2>/dev/null | head -20"))
print(sh("ls /data/user_de/0/com.transsion.atomiccore/files/tpk_package/ 2>/dev/null | wc -l"))

# 搜索总结卡相关的 TPK
print("=== search summary TPK ===")
print(sh("ls /data/user_de/0/com.transsion.atomiccore/files/tpk_package/ 2>/dev/null | grep -i 'summary\\|annual\\|monthly\\|report'"))

# 检查 brain 的规则缓存（可能在 shared_prefs 或数据库）
print("=== brain prefs ===")
print(sh("ls /data/data/com.transsion.atomicbrain/shared_prefs/ 2>/dev/null"))
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/shared_prefs/ 2>/dev/null"))

# 检查 brain 的数据库
print("=== brain databases ===")
print(sh("ls /data/data/com.transsion.atomicbrain/databases/ 2>/dev/null"))
print(sh("ls /data/user_de/0/com.transsion.atomicbrain/databases/ 2>/dev/null"))
