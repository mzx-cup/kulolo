import subprocess, sys, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 收起通知栏（向下滑会展开，这里用 HOME + 上滑）
sh("input keyevent KEYCODE_HOME")
time.sleep(2)
sh("input swipe 540 1500 540 600 300")  # 上滑收起通知栏
time.sleep(1)
print("焦点:", sh("dumpsys window | grep mCurrentFocus | head -1"))

# 服务健康检查
import urllib.request, json
try:
    with urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=5) as r:
        print("service ok:", json.loads(r.read()).get('ok'))
except Exception as e:
    print("service err:", e)
