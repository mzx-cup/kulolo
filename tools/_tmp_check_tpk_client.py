import subprocess, time, json

SERIAL = "4426831000001993"

def sh(cmd):
    r = subprocess.run(["adb", "-s", SERIAL, "shell", cmd], capture_output=True, timeout=30)
    return r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")

# 检查 TPK 客户端
print("=== tpk client ===")
print(sh("pm list packages | grep -i 'tpk\\|client\\|example'"))

# 检查所有 transsion 包
print("=== transsion packages ===")
print(sh("pm list packages | grep transsion"))

# 检查 DemoHost
print("=== demohost ===")
print(sh("pm list packages | grep -i 'demo\\|host'"))

# 检查 brain 的 shared_prefs（用 run-as 试试）
print("=== brain prefs ===")
print(sh("run-as com.transsion.atomicbrain ls shared_prefs/ 2>/dev/null || echo 'no run-as'"))

# 检查 brain 的文件目录
print("=== brain files ===")
print(sh("run-as com.transsion.atomicbrain ls files/ 2>/dev/null || echo 'no run-as'"))

# 检查 core 的文件目录
print("=== core files ===")
print(sh("run-as com.transsion.atomiccore ls files/ 2>/dev/null || echo 'no run-as'"))
