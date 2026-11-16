"""清 dedup 缓存 -> 写新短信 -> departTime 驱动时钟 -> 触发 -> 截 AI Suggestions 小部件。
缓存清法：时钟推到旧行程发车+1h 之后派 TIME_TICK 让 checkTrain removeTripByKey。
"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_body_for, _device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION, LEAD_BY_KIND)
ADB=r"C:\Program Files\ADB\adb.exe"; SER="ASALE3741B000022"
def sh(a): return subprocess.run([ADB,"-s",SER]+a,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60).stdout
def dispatch(dtn,p):
    cmd=["shell","am","start-foreground-service","--user","0","-n",MOCK_COMPONENT,"-a",CORE_ACTION,
         "--es","data_type",dtn,"--es","action_type","listener","--es","json_data",p]
    return subprocess.run([ADB,"-s",SER]+cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30).stdout.strip()
def dev_epoch(): return int(sh(["shell","date","+%s"]).strip().split()[-1])
def shot(p): subprocess.run(["cmd","/c",f'"{ADB}" -s {SER} exec-out screencap -p > {p}'],capture_output=True)
class R:
    def step(s,t): print("  ",t)
    def ok(s,t): print("  OK",t)
    def log(s,t): print("  -",t)
r=R(); dev=Device(serial=SER)
fans=_fans_rom(dev); sender=SENDER_FANS if fans else SENDER_NON_FANS
lead=LEAD_BY_KIND.get("transfer",90)

print("=== 1) 清 dedup 缓存（时钟推远 + TIME_TICK 过期清理）===")
far=dt.datetime.now()+dt.timedelta(days=40)
sh(["shell","cmd","alarm","set-time",str(int(far.timestamp()*1000))])
dispatch("TIME_TICK","{}"); time.sleep(3)
print("  过期清理后:", sh(["shell","date"]).strip())

print("=== 2) 写新短信 ===")
day=_device_date(dev)+dt.timedelta(days=1); body=_body_for("transfer",day)
ensure_write_sms(dev,r)
insert_sms(dev,r,sender=sender,body=body,when=dt.datetime.fromtimestamp(dev_epoch()),restricted=True)
print("  等解析...")
subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
dep=None
for _ in range(15):
    time.sleep(1)
    out=subprocess.run([ADB,"-s",SER,"logcat","-d","-t","400"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=40).stdout
    m=re.search(r"saveTrainData:\s*departTime=(\d+)",out)
    if m: dep=int(m.group(1)); break
print("  departTime:",dep)
if not dep:
    print("  仍未解析，日志：")
    for l in out.splitlines():
        if re.search(r"saveTrain|has cache|scene=|extract",l): print("   ",l.strip()[-90:])
    sys.exit(1)

print("=== 3) departTime 驱动时钟 + 触发 ===")
target=dt.datetime.fromtimestamp(dep/1000)-dt.timedelta(minutes=lead)
sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
print("  时钟:",sh(["shell","date"]).strip())
dispatch("TIME_TICK","{}"); time.sleep(7)

print("=== 4) 截 AI Suggestions 小部件 ===")
dev.key("KEYCODE_HOME"); time.sleep(1.5)
try:
    nodes=dev.dump()
    texts=[(getattr(n,"text","") or "").strip() for n in nodes if (getattr(n,"text","") or "").strip()]
    print("  桌面文本:", " | ".join(texts[:40]))
    hit=[k for k in ("接驳","打车","公交","地铁","换乘","G3357","重庆","成都","出行","待出行") if any(k in t for t in texts)]
    print("  命中:",hit)
except Exception as e: print("  dump err",e)
shot(r"D:\代码\phone-remote\_tmp_transfer_hit.png")
print("  截图 _tmp_transfer_hit.png")
