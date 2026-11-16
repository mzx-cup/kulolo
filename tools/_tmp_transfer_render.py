"""确认 AITIPS_Transfer_Ride 是否过得了渲染 filter（对比 flight_reminder 的 65424 错配）。
抓 TACS-SwitchUtils checkSwitch / ServiceDispatchManager / availableIntent / tpkPackageList 里 transfer 相关。
"""
import sys, time, subprocess, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from scenario_courier import ensure_write_sms, insert_sms
from scenario_train_card import (_body_for, _device_date, _fans_rom, SENDER_FANS, SENDER_NON_FANS,
                                 MOCK_COMPONENT, CORE_ACTION)
import datetime as dt

ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"
LOG = r"D:\代码\phone-remote\_tmp_tlog.txt"

def sh(args):
    return subprocess.run([ADB,"-s",SER]+args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
def dispatch(dt_name, payload):
    cmd = ["shell","am","start-foreground-service","--user","0","-n",MOCK_COMPONENT,"-a",CORE_ACTION,
           "--es","data_type",dt_name,"--es","action_type","listener","--es","json_data",payload]
    return subprocess.run([ADB,"-s",SER]+cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout.strip()

dev = Device(serial=SER)
# 后台流式 logcat
subprocess.run([ADB,"-s",SER,"logcat","-c"], capture_output=True, timeout=30)
p = subprocess.Popen([ADB,"-s",SER,"logcat","-v","time"], stdout=open(LOG,"w"), stderr=subprocess.DEVNULL)

# 派一个 TIME_TICK 刷渲染侧（不重发短信，省事），同时抓 switch/transfer 渲染门
dispatch("TIME_TICK","{}")
time.sleep(6)
p.terminate(); time.sleep(1)

print("=== transfer 渲染门相关 ===")
for l in open(LOG, encoding="utf-8", errors="replace"):
    if re.search(r"Transfer_Ride|flight_reminder|flightshuttle|40503|65424|65376|checkSwitch|availableIntent|intent not available|service not available|dispatchServices|handleCreateOrUpdateIntent", l):
        print("  ", l.strip()[-170:])
