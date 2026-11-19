import subprocess, sys, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 收通知栏 + 回桌面
sh("input keyevent KEYCODE_BACK")
time.sleep(1)
sh("input keyevent KEYCODE_HOME")
time.sleep(2)
print("焦点:", sh("dumpsys window | grep mCurrentFocus | head -1"))

# 恢复语言为中文（任务开始时用户说系统语言中文；现在可能是 ar-EG）
print("\n当前 locale:", sh("getprop persist.sys.locale"))
