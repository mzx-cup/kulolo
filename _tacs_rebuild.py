
import subprocess, time, sys, re
S = "ASALE3741B000022"
def sh(cmd, timeout=90):
    p = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return (p.stdout or "") + (p.stderr or "")

print("=== before: TPK version keys ===")
print(sh("pm clear ---", 5) if False else "")
# 1) 清 TACS 数据（含 SP_KEY_ASSETS_TPK_VERSION），强制 assets 重建
print("[1] pm clear com.transsion.atomiccore ->", sh("pm clear com.transsion.atomiccore"))
time.sleep(3)
sh("logcat -c")
# 2) 唤醒 TACS 进程（content query 会拉起 provider）
print("[2] wake provider ->", sh('content query --uri content://com.transsion.tcs.channel.provider/atomicCheckIntentId/transsion.intent.aitips.AITIPS_Worship_Mode').strip()[:200])
time.sleep(12)
# 3) 再查一次意图定义（重建后应为 result=1）
print("[3] check intentId ->", sh('content query --uri content://com.transsion.tcs.channel.provider/atomicCheckIntentId/transsion.intent.aitips.AITIPS_Worship_Mode').strip()[:200])
time.sleep(2)
print("[4] pid ->", sh("pidof com.transsion.atomiccore").strip())
# 4) 抓关键日志
log = sh("logcat -d -t 6000")
open(r"D:\代码\phone-remote\_worship_logs\tacs_cleared.log", "w", encoding="utf-8").write(log)
print("[5] log lines:", len(log.splitlines()))
for key in ["loadIntentDefinitionInfo", "updateTpkDownloadInfoFromAssets", "getPrebuildTpkList", "updateWidgetServiceFromAssets", "try to fix", "toIntentDefinition"]:
    hits = [l for l in log.splitlines() if key in l]
    print(f"  {key}: {len(hits)}")
    for h in hits[:3]:
        print("    ", h[:220])
print("=== tpkConfigInfoList 行（找 18808）===")
for l in log.splitlines():
    if "tpkConfigInfoList" in l:
        print("  HAS18808 =", "18808" in l, "| len", len(l))
        print("  ", l[:400])
