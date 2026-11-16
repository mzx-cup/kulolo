"""端到端确认接驳卡：走 scenario 同款流程，后台流式 logcat，抓 transferRide:sent + sendTrainIntent + 渲染侧 dispatch/filter。"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_body_for, _device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION, LEAD_BY_KIND)

ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"; LOG = r"D:\代码\phone-remote\_tmp_tlog.txt"
def sh(a): return subprocess.run([ADB,"-s",SER]+a, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
def dispatch(dt_name, payload):
    cmd=["shell","am","start-foreground-service","--user","0","-n",MOCK_COMPONENT,"-a",CORE_ACTION,
         "--es","data_type",dt_name,"--es","action_type","listener","--es","json_data",payload]
    return subprocess.run([ADB,"-s",SER]+cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout.strip()
def dev_epoch(): return int(sh(["shell","date","+%s"]).strip().split()[-1])

dev = Device(serial=SER)
fans=_fans_rom(dev); sender=SENDER_FANS if fans else SENDER_NON_FANS
day=_device_date(dev)+dt.timedelta(days=1); body=_body_for("transfer",day)
lead=LEAD_BY_KIND.get("transfer",90)

subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
p=subprocess.Popen([ADB,"-s",SER,"logcat","-v","time"],stdout=open(LOG,"w"),stderr=subprocess.DEVNULL)

ensure_write_sms(dev, None) if False else ensure_write_sms(dev, type("R",(),{"step":lambda s,t:print("  ",t),"ok":lambda s,t:print("  OK",t),"log":lambda s,t:print("  -",t)})())
when=dt.datetime.fromtimestamp(dev_epoch())
insert_sms(dev, type("R",(),{"step":lambda s,t:print("  ",t),"ok":lambda s,t:print("  OK",t),"log":lambda s,t:print("  -",t)})(),
           sender=sender, body=body, when=when, restricted=True)
print("短信写入，等解析...")
dep_ms=None
for _ in range(15):
    time.sleep(1)
    for l in open(LOG,encoding="utf-8",errors="replace"):
        m=re.search(r"saveTrainData:\s*departTime=(\d+)",l)
        if m: dep_ms=int(m.group(1)); break
    if dep_ms: break
print("departTime:", dep_ms)
if dep_ms:
    dep=dt.datetime.fromtimestamp(dep_ms/1000); target=dep-dt.timedelta(minutes=lead)
    print(f"depart={dep} -> 时钟 {target}（-{lead}min）")
    sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
    print("设备时间:", sh(["shell","date"]).strip())
    dispatch("TIME_TICK","{}")
    print("派 TIME_TICK，等 8s...")
    time.sleep(8)
p.terminate(); time.sleep(1)

print("\n=== 接驳卡全链 ===")
for l in open(LOG,encoding="utf-8",errors="replace"):
    if re.search(r"transferRide|sendTransferRide|sendTrainIntent|AITIPS_Transfer|replayMain|isFansTrainTip|saveTrainData:|checkTrain:|enforceDisplay|dispatchServices.*Transfer|handleCreateOrUpdateIntent.*Transfer|filter by intentDefinition",l):
        print("  ",l.strip()[-170:])
