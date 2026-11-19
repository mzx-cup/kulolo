import subprocess, sys, time
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 清 logcat，重启 launcher，抓 AnnualSummary 的 TpkConfig 完整字段 vs 正常卡的对比
sh("logcat -c")
sh("am force-stop com.transsion.launcher3")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(8)

# 抓 TpkConfig 里 AnnualSummary 的完整配置（含 switchKey/subGroupKey/enableStatus）
print("=== AnnualSummary TpkConfig 完整字段 ===")
out = sh("logcat -d | grep -E 'annual_summary|AnnualSummary|serviceId=40701' | head -20")
print(out if out else "(none)")

# 抓 CardConfig 对 AnnualSummary 的判定
print("\n=== CardConfig/TpkCardFilter 对 AnnualSummary 判定 ===")
out = sh("logcat -d | grep -iE 'CardConfig|TpkCardFilter' | grep -iE 'annual|summary|not found|skip|isSettingValid=false' | head -20")
print(out if out else "(none)")
