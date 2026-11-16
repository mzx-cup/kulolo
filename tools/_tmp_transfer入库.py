"""用 device.screenshot_png()(已验证能产出其它卡 PNG) 抓接驳卡入库。
走已验证的触发链：sender=12306 + 写入窗(depart-4h) + departTime 驱动时钟(depart-45min) + TIME_TICK。
触发后回桌面找 AI Suggestions 小部件，截图入库到 cards 目录。
"""
import sys, time, subprocess, datetime as dt, re, shutil, os
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION, LEAD_BY_KIND, FROM_STATION, TO_STATION,
                                 DEPART_HOUR, DEPART_MINUTE)
ADB=r"C:\Program Files\ADB\adb.exe"; SER="ASALE3741B000022"; LOG=r"D:\代码\phone-remote\_tmp_tlog.txt"
CARDS=r"D:\Users\admin\AppData\Roaming\phone-remote\cards"
def sh(a): return subprocess.run([ADB,"-s",SER]+a,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60).stdout
def dispatch(dtn,p):
    cmd=["shell","am","start-foreground-service","--user","0","-n",MOCK_COMPONENT,"-a",CORE_ACTION,
         "--es","data_type",dtn,"--es","action_type","listener","--es","json_data",p]
    return subprocess.run([ADB,"-s",SER]+cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30).stdout.strip()
def dev_epoch(): return int(sh(["shell","date","+%s"]).strip().split()[-1])
class R:
    def step(s,t): print("  ",t)
    def ok(s,t): print("  OK",t)
    def log(s,t): print("  -",t)
r=R(); dev=Device(serial=SER)
fans=_fans_rom(dev); sender=SENDER_FANS if fans else SENDER_NON_FANS
lead=LEAD_BY_KIND.get("transfer",90)

TRAIN_NO="G1234"
day=_device_date(dev)+dt.timedelta(days=1)
depart_at=dt.datetime(day.year,day.month,day.day,DEPART_HOUR,DEPART_MINUTE)
body=(f"【12306】莓兔冻购票成功，{day.month}月{day.day}日{TRAIN_NO}次06车11C二等座，"
      f"{FROM_STATION}{DEPART_HOUR:02d}:{DEPART_MINUTE:02d}开往{TO_STATION}。铁警提示与详情: s.12306.cn/s/y/CFshrT")

print("=== 1) 时钟到发车前 4h，写短信 ===")
write_at=depart_at-dt.timedelta(hours=4)
sh(["shell","cmd","alarm","set-time",str(int(write_at.timestamp()*1000))])
ensure_write_sms(dev,r)
subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
p=subprocess.Popen([ADB,"-s",SER,"logcat","-v","time"],stdout=open(LOG,"w"),stderr=subprocess.DEVNULL)
insert_sms(dev,r,sender=sender,body=body,when=dt.datetime.fromtimestamp(dev_epoch()),restricted=True)
print("  等解析...")
dep=None
for _ in range(16):
    time.sleep(1)
    for l in open(LOG,encoding="utf-8",errors="replace"):
        m=re.search(r"saveTrainData:\s*departTime=(\d+)",l)
        if m: dep=int(m.group(1)); break
    if dep: break
print("  departTime:",dep)
if not dep:
    p.terminate(); print("!! 未解析"); sys.exit(1)

print("=== 2) 时钟到发车前 45min，触发 ===")
target=dt.datetime.fromtimestamp(dep/1000)-dt.timedelta(minutes=lead)
sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
dispatch("TIME_TICK","{}"); time.sleep(8)
p.terminate(); time.sleep(1)
for l in open(LOG,encoding="utf-8",errors="replace"):
    if re.search(r"transferRide:sent|sendTransferRide",l): print("  ",l.strip()[-130:])

print("=== 3) 回桌面找小部件并截图 ===")
dev.key("KEYCODE_HOME"); time.sleep(1.8)
# 翻页找卡面
KWS=("接驳","打车","公交","地铁","换乘","G1234","重庆","成都","出行","待出行","跳转")
found=False
for pg in range(4):
    try: nodes=dev.dump()
    except Exception as e: print("  dump err",e); nodes=[]
    texts=[(getattr(n,"text","") or "").strip() for n in nodes if (getattr(n,"text","") or "").strip()]
    hit=[k for k in KWS if any(k in t for t in texts)]
    print(f"  [屏{pg}] {' | '.join(texts[:22])}")
    if hit:
        print("  *** 命中:",hit); found=True; break
    dev.swipe(1180-200,1300,1180-950,1300,420); time.sleep(1.2)

# 用 device.screenshot_png() 抓（已验证能出 PNG）
try:
    png=dev.screenshot_png()
    out=os.path.join(CARDS,"train_transfer_ride.png")
    open(out,"wb").write(png)
    print(f"  入库 {out} ({len(png)} bytes) found={found}")
except Exception as e:
    print("  screenshot_png err",e)
