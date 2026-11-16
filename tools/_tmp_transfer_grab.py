"""触发接驳卡后立刻用 dev.dump()(自带重试) dump 全部文本，找卡面文案；命中就 screencap。
流程复用已验证的 sender=12306 + 设备 epoch + departTime 驱动时钟。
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
r=R()
dev=Device(serial=SER)
fans=_fans_rom(dev); sender=SENDER_FANS if fans else SENDER_NON_FANS
day=_device_date(dev)+dt.timedelta(days=1); body=_body_for("transfer",day); lead=LEAD_BY_KIND.get("transfer",90)

ensure_write_sms(dev,r)
insert_sms(dev,r,sender=sender,body=body,when=dt.datetime.fromtimestamp(dev_epoch()),restricted=True)
print("等解析...")
subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
dep=None
for _ in range(15):
    time.sleep(1)
    out=subprocess.run([ADB,"-s",SER,"logcat","-d","-t","400"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=40).stdout
    m=re.search(r"saveTrainData:\s*departTime=(\d+)",out)
    if m: dep=int(m.group(1)); break
print("departTime:",dep)
if dep:
    target=dt.datetime.fromtimestamp(dep/1000)-dt.timedelta(minutes=lead)
    sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
    print("时钟:",sh(["shell","date"]).strip(),"->派 TIME_TICK")
    dispatch("TIME_TICK","{}")
    time.sleep(7)

print("\n=== 桌面 dump 全文 ===")
dev.key("KEYCODE_HOME"); time.sleep(1.5)
for pg in range(4):
    try: nodes=dev.dump()
    except Exception as e: print("dump err",e); nodes=[]
    alltext=[]
    for n in nodes:
        t=(getattr(n,"text","") or "")+(getattr(n,"desc","") or "")
        if t.strip(): alltext.append(t.strip())
    joined=" | ".join(alltext)
    print(f"[屏{pg}] {joined[:400]}")
    hit=[k for k in ("接驳","打车","公交","地铁","换乘","G3357","重庆","成都","出行","待出行","Transit","Transfer") if k in joined]
    if hit:
        print("  *** 命中:",hit)
        shot(r"D:\代码\phone-remote\_tmp_transfer_hit.png")
        print("  截图 _tmp_transfer_hit.png"); break
    dev.swipe(1180-200,1300,1180-950,1300,420); time.sleep(1.2)
