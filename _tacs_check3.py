
import subprocess, re
S = "ASALE3741B000022"
def sh(cmd, timeout=120):
    p = subprocess.run(["adb","-s",S,"shell",cmd], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return ((p.stdout or "")+(p.stderr or "")).strip()

log = sh("logcat -d")
open(r"D:\代码\phone-remote\_worship_logs\tacs_after_clear.log","w",encoding="utf-8").write(log)
lines = log.splitlines()
print("total lines:", len(lines))
print("=== TPK 表加载/Map 日志 ===")
for key in ["TpkConfigInfoMapDb","loadTpkConfigInfo","tpkConfigInfoMapDb","StaticManager","getTpkConfigByIntentId","TpkDownloadInfoMapDb","loadTpkDownloadInfo"]:
    hits = [l for l in lines if key in l]
    print(f"{key}: {len(hits)}")
    for h in hits[:2]:
        print("   ", h[:250])
print()
print("=== 找 18808 的完整上下文（SwitchUtils 全列表）===")
for l in lines:
    if "not in [" in l:
        m = re.search(r"not in \[([^\]]*)\]", l)
        if m:
            ids = [x.strip() for x in m.group(1).split(",")]
            print("列表 serviceId 数量:", len(ids), "| HAS_18808:", "18808" in ids)
            print("全列表:", ",".join(ids))
            break
