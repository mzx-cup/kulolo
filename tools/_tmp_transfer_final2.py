"""最终抓取：流式 logcat + 新车次(G1234)绕过 dedup + departTime 驱动时钟 + 截 AI Suggestions 小部件。
关键：流式 logcat 到文件（不是 -t 400，会被 watchdog 噪声刷掉 saveTrainData）。
"""
import sys, time, subprocess, datetime as dt, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION, LEAD_BY_KIND, FROM_STATION, TO_STATION,
                                 DEPART_HOUR, DEPART_MINUTE, _shq)
ADB=r"C:\Program Files\ADB\adb.exe"; SER="ASALE3741B000022"; LOG=r"D:\代码\phone-remote\_tmp_tlog.txt"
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

TRAIN_NO="G1234"  # 新车次绕过 dedup
day=_device_date(dev)+dt.timedelta(days=1)
body=(f"【12306】莓兔冻购票成功，{day.month}月{day.day}日{TRAIN_NO}次06车11C二等座，"
      f"{FROM_STATION}{DEPART_HOUR:02d}:{DEPART_MINUTE:02d}开往{TO_STATION}。铁警提示与详情: s.12306.cn/s/y/CFshrT")
print(f"sender={sender} day={day} body={body[:40]}")

print("=== 写新短信（先设时钟到发车前 4h，落 6h 写入窗内）===")
# 发车日 18:40 是确定的（day 的 DEPART_HOUR:DEPART_MINUTE），先算 depart
depart_at=dt.datetime(day.year,day.month,day.day,DEPART_HOUR,DEPART_MINUTE)
write_at=depart_at-dt.timedelta(hours=4)   # 落在发车前 6h 内（否则 saveTrainData 拒）
sh(["shell","cmd","alarm","set-time",str(int(write_at.timestamp()*1000))])
print("  写短信时钟:",sh(["shell","date"]).strip())
ensure_write_sms(dev,r)
# ★先开流式 logcat，再 insert_sms —— 否则 insert 后的 logcat -c 会把 saveTrainData 事件冲掉
subprocess.run([ADB,"-s",SER,"logcat","-c"],capture_output=True,timeout=30)
p=subprocess.Popen([ADB,"-s",SER,"logcat","-v","time"],stdout=open(LOG,"w"),stderr=subprocess.DEVNULL)
insert_sms(dev,r,sender=sender,body=body,when=dt.datetime.fromtimestamp(dev_epoch()),restricted=True)

print("=== 抓 departTime ===")
dep=None
for _ in range(16):
    time.sleep(1)
    for l in open(LOG,encoding="utf-8",errors="replace"):
        m=re.search(r"saveTrainData:\s*departTime=(\d+)",l)
        if m: dep=int(m.group(1)); break
    if dep: break
print("departTime:",dep)
if dep:
    target=dt.datetime.fromtimestamp(dep/1000)-dt.timedelta(minutes=lead)
    sh(["shell","cmd","alarm","set-time",str(int(target.timestamp()*1000))])
    print("时钟:",sh(["shell","date"]).strip())
    dispatch("TIME_TICK","{}"); time.sleep(8)
p.terminate(); time.sleep(1)
print("=== 触发侧日志 ===")
for l in open(LOG,encoding="utf-8",errors="replace"):
    if re.search(r"transferRide:sent|sendTransferRide|saveTrainData:|isFansTrainTip|replayMain sent",l):
        print("  ",l.strip()[-150:])

print("=== 截 AI Suggestions 小部件 ===")
dev.key("KEYCODE_HOME"); time.sleep(1.6)
try:
    nodes=dev.dump()
    texts=[(getattr(n,"text","") or "").strip() for n in nodes if (getattr(n,"text","") or "").strip()]
    hit=[k for k in ("接驳","打车","公交","地铁","换乘","G1234","重庆","成都","出行","待出行") if any(k in t for t in texts)]
    print("  桌面文本:", " | ".join(texts[:35]))
    print("  命中:",hit)
except Exception as e: print("  dump err",e)
shot(r"D:\代码\phone-remote\_tmp_transfer_hit.png")
print("  截图 _tmp_transfer_hit.png")
