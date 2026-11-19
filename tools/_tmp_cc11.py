import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 触发 REQUEST_CONFIG 广播，观察 intent 定义是否重新下载
sh("logcat -c")
print("=== REQUEST_CONFIG ===")
print(sh("am broadcast -a com.transsion.atomicbrain.REQUEST_CONFIG -n com.transsion.atomicbrain/.debug.DebugService"))
time.sleep(8)

# 观察 intent 定义下载
print("\n=== intent 定义下载日志 ===")
out = sh("logcat -d | grep -iE 'IntentDefinition|intentDefinition|getIntentData|getIntentOperationInfo|IntentOperation|updateIntentDefinition|intentList|intent_def|IntentData' | head -30")
print(out if out else "(none)")

# 观察 getIntentData 返回值
print("\n=== getIntentData / getIntentOperationInfo 返回 ===")
out = sh("logcat -d | grep -iE 'intentList|newList|intentIdList|availableIntent|operationInfo' | head -30")
print(out if out else "(none)")

# 关键：查 AITIPS_AnnualSummary 在哪个 intent 定义列表里
print("\n=== AITIPS_AnnualSummary 相关所有日志 ===")
out = sh("logcat -d | grep 'AnnualSummary' | head -30")
print(out if out else "(none)")
