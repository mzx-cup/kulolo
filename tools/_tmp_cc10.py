import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# CardConfig 注册表来源。观察 getImportantCardConfig/getBriefingCardConfig 执行后 CardConfig 变化
# 这两个定时任务延迟 ~155s/147s
sh("logcat -c")
sh("am force-stop com.transsion.launcher3")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(3)

print("=== CardConfig 初始化/加载日志（含 intent 注册）===")
out = sh("logcat -d | grep -iE 'CardConfig' | grep -ivE 'isIntentSettingValid|mCardConfig' | head -50")
print(out if out else "(none)")

print("\n=== 找 intent 注册/定义来源 ===")
out = sh("logcat -d | grep -iE 'getImportantCardConfig|getBriefingCardConfig|ImportantCardConfig|BriefingCardConfig|registerIntent|addIntent|intentId.*register|CardConfigManager|IntentSetting' | head -40")
print(out if out else "(none)")

# 检查 atomiccore 是否有 settings 数据库可读
print("\n=== atomiccore data dirs (non-root 可读尝试) ===")
print(sh("ls -la /data/user_de/0/com.transsion.atomiccore/ 2>/dev/null | head -20"))
print(sh("ls -la /sdcard/Android/data/com.transsion.atomiccore/ 2>/dev/null | head -20"))
