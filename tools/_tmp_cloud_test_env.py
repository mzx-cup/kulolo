"""CloudActivity 切测试环境 + 更新 TCS/TPK 配置，看 flight_reminder(65424) 能否变可用。
CloudActivity rid（1080x2364）：rb_prod(26,355,258,439) rb_test(284,355,516,439)
btn_update_tcs_config(26,2070,365,2196) btn_update_tcs_cloud_data(26,2222,451,2348)。
"""
import subprocess, re, sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device

ADB = r"C:\Program Files\ADB\adb.exe"
SER = "ASALE3741B000022"

def raw(cmd, timeout=25):
    r = subprocess.run([ADB, "-s", SER, "shell"] + cmd, capture_output=True, text=True,
                       timeout=timeout, encoding="utf-8", errors="replace")
    return r.stdout

dev = Device(serial=SER)

# 1) 起 CloudActivity
print("=== 启动 CloudActivity ===")
print(raw(["am", "start", "-n", "com.example.tpk.client/.CloudActivity"])[:120])
time.sleep(3)

# 2) dump 看当前环境（找 rb_prod/rb_test checked 状态）
nodes = dev.dump()
def desc(n):
    return f"{n.rid} checked={getattr(n,'checked',None)} cls={n.cls} text={n.text!r} bounds={n.bounds}"
for n in nodes:
    if n.rid in ("rb_prod","rb_test","btn_update_tcs_config","btn_update_tcs_cloud_data",
                 "btn_update_tpk","btn_refresh","et_mock_country","btn_save_dev_options"):
        print(" ", desc(n))

# 3) 点 rb_test（切测试环境）
print("\n=== 切测试环境 rb_test ===")
try:
    dev.tap(400, 397)  # rb_test 中心
    time.sleep(1.5)
except Exception as e:
    print("tap err", e)

# 4) 点 btn_update_tcs_config（更新 TCS 配置）
print("=== 更新 TCS 配置 ===")
try:
    dev.tap(195, 2133)  # btn_update_tcs_config
    time.sleep(4)
except Exception as e:
    print("tap err", e)

# 5) 点 btn_update_tcs_cloud_data
print("=== 更新云端数据 ===")
try:
    dev.tap(238, 2285)  # btn_update_tcs_cloud_data
    time.sleep(6)
except Exception as e:
    print("tap err", e)

# 6) 抓 TPK 下载/配置日志
out = raw(["logcat", "-d", "-t", "3000"], 30)
lines = out.splitlines()
def show(pat, label, limit=20, anti=r"ThermalEngine|StaticManager|PDCPUFT|lmkd"):
    rx = re.compile(pat, re.I); ax = re.compile(anti, re.I)
    hits = [l for l in lines if rx.search(l) and not ax.search(l)]
    print(f"\n=== {label} ({len(hits)}) ===")
    for l in hits[-limit:]:
        print(l[:260])

show(r"CloudTpkDownloader|downloadTpk|TACS-Cloud|TpkConfig|tpkPackageList|getTpkConfigByIntentId", "tpk config", 20)
show(r"flight_reminder|65424|65376|flightreminder", "flight id", 15)
show(r"环境|environment|test|prod|TCS.*config|updateConfig", "env switch", 15)
