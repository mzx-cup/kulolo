import subprocess, sys, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 1. 检查并恢复设备时间（场景可能把时间设到了 2036 年）
print("=== 当前设备时间 ===")
print(sh("date"))
print(sh("getprop persist.sys.timezone"))

# 2. 恢复自动时间
print("\n=== 恢复自动时间 ===")
print(sh("settings put global auto_time 1"))
time.sleep(1)
print("auto_time =", sh("settings get global auto_time"))
print("恢复后时间:", sh("date"))

# 3. 检查当前屏幕状态
print("\n=== 当前焦点 ===")
print(sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' | head -3"))
