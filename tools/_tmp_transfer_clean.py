"""干净抓取：触发接驳卡 -> 直接停在 HOME（不翻页）-> 截图入库 + 出裁剪图给用户看。"""
import sys, time, subprocess, datetime as dt, re, os
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION, LEAD_BY_KIND, FROM_STATION, TO_STATION,
                                 DEPART_HOUR, DEPART_MINUTE)
from PIL import Image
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

# 1) 写短信（发车前 4h 窗内）
write_at=depart_at-dt.timedelta(hours=4)
sh(["shell","cmd","alarm","set-time",str(int(write_at.timestamp()*1000))])
ensure_write_sms(dev,r)
subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
p=subprocess.Popen([ADB,"-s",SER,"logcat","-v","time"],stdout=open(LOG,"w"),stderr=subprocess.DEVNULL)
insert_sms(dev,r,sender=sender,body=body,when=dt.datetime.fromtimestamp(dev_epoch()),restricted=True)
dep=None
for _ in range(16):
    time.sleep(1)
    for l in open(LOG,encoding="utf-8",errors="replace"):
        m=re.search(r"saveTrainData:\s*departTime=(\d+)",l)
        if m: dep=int(m.group(1)); break
    if dep: break
print("departTime:",dep)
if not dep: p.terminate(); sys.exit("!! 未解析")

# 2) 触发（发车前 45min）
target=dt.datetime.fromtimestamp(dep/1000)-dt.timedelta(minutes=lead)
sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
dev.key("KEYCODE_HOME"); time.sleep(1.2)   # 先回桌面，让卡片渲染到桌面小部件
dispatch("TIME_TICK","{}"); time.sleep(8)
p.terminate()
for l in open(LOG,encoding="utf-8",errors="replace"):
    if re.search(r"transferRide:sent|sendTransferRide",l): print("  ",l.strip()[-120:])

# 3) 直接截图（停在 HOME，不翻页）
png=dev.screenshot_png()
out=os.path.join(CARDS,"train_transfer_ride.png")
open(out,"wb").write(png)
im=Image.open(out); w,h=im.size
print(f"入库 {out} {im.size} {len(png)}B")
# 裁 AI Suggestions 小部件区（桌面上半），给用户看
crop=im.crop((0,0,w,int(h*0.42)))
crop.save(r"D:\代码\phone-remote\_tmp_transfer_crop.png")
print("裁剪上半屏 -> _tmp_transfer_crop.png", crop.size)
