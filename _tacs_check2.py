
import subprocess, time
S = "ASALE3741B000022"
def sh(cmd, timeout=90):
    p = subprocess.run(["adb", "-s", S, "shell", cmd], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return ((p.stdout or "") + (p.stderr or "")).strip()

print("=== 1) TACS 数据目录 ===")
print(sh("ls /data/data/com.transsion.atomiccore/ 2>&1"))
print("=== 2) 找 tpk 文件 ===")
print(sh("find /data/data/com.transsion.atomiccore -name '*.tpk' 2>/dev/null | wc -l"))
print(sh("find /data/data/com.transsion.atomiccore -iname '*worship*' 2>/dev/null"))
print("=== 3) files/ 下 ===")
print(sh("ls -R /data/data/com.transsion.atomiccore/files 2>&1 | head -40"))
print("=== 4) 完整日志里找 18808 ===")
log = sh("logcat -d -t 20000")
open(r"D:\代码\phone-remote\_worship_logs\tacs_cleared2.log","w",encoding="utf-8").write(log)
lines = log.splitlines()
print("log lines:", len(lines))
hits = [l for l in lines if "18808" in l]
print("18808 命中行数:", len(hits))
for h in hits[:8]: print("  ", h[:300])
print("=== 5) worship 相关日志 ===")
for l in lines:
    if "worship" in l.lower():
        print("  ", l[:300])
