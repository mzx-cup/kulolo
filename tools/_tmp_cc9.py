import subprocess, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
S = "4426831000001993"

def sh(cmd, t=15):
    r = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True, timeout=t, encoding='utf-8', errors='replace')
    return r.stdout.strip()

# 关键线索:
# 1. getSuggestionSettings resultString: {"groupList":[],"version":1}  <- groupList 空
# 2. settingsDefinitionVersion=20261110000101 vs downloadSettingVersion=20261118152717 (download 更新)
# 3. SettingsManager: not tecno  <- 设备是 Infinix 非 TECNO

# 查 brand/model 与 SettingsManager 关系
print("=== device brand/model ===")
print(sh("getprop ro.product.brand"))
print(sh("getprop ro.product.model"))
print(sh("getprop ro.product.manufacturer"))
print(sh("getprop ro.build.fingerprint | head -1"))

# 查 settingsDefinition 数据库内容
print("\n=== atomiccore databases ===")
print(sh("ls -la /data/user_de/0/com.transsion.atomiccore/databases/ 2>/dev/null"))
print(sh("ls -la /data/user/0/com.transsion.atomiccore/databases/ 2>/dev/null"))

# 查 download setting version 相关日志（是否下载了空配置）
sh("logcat -c")
sh("am force-stop com.transsion.atomiccore")
time.sleep(2)
sh("input keyevent KEYCODE_HOME")
time.sleep(8)
print("\n=== download setting / settingsDefinition download ===")
out = sh("logcat -d | grep -iE 'downloadSetting|DownloadSetting|settingsDefinition|SettingsDefinition|getSettingsConfig|settingsConfig|download.*setting|setting.*download' | head -40")
print(out if out else "(none)")

# 查 SettingsManager: not tecno 上下文
print("\n=== SettingsManager not tecno context ===")
out = sh("logcat -d | grep -iE 'not tecno|isTecno|is_tecno|Tecno' | head -20")
print(out if out else "(none)")
