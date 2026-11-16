"""稳健抓接驳卡截图：回桌面 -> 翻页找关键词 -> 用 dev.dump()(自带重试) -> screencap。"""
import sys, time, subprocess
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
ADB = r"C:\Program Files\ADB\adb.exe"; SER = "ASALE3741B000022"
dev = Device(serial=SER)
KWS = ("接驳","打车","公交","地铁","换乘","G3357","重庆","成都","出行","出发")

def shot(path):
    subprocess.run(["cmd","/c",f'"{ADB}" -s {SER} exec-out screencap -p > {path}'], capture_output=True)

dev.key("KEYCODE_HOME"); time.sleep(1.0)
for i, (x1,x2) in enumerate([(-200,-950),(-950,-200),(-200,-950)]):
    try:
        nodes = dev.dump()
    except Exception as e:
        print("dump err", e); nodes = []
    hit = []
    for n in nodes:
        tx = (getattr(n,"text","") or "") + (getattr(n,"desc","") or "")
        if any(k in tx for k in KWS):
            hit.append(tx[:40])
    print(f"[swipe {i}] nodes={len(nodes)} hit={hit[:4]}")
    if hit:
        shot(r"D:\代码\phone-remote\_tmp_transfer_hit.png")
        print("  -> 命中，截图 _tmp_transfer_hit.png")
        break
    dev.swipe(1180 + x1, 1180, 1180 + x2, 1180, 420) if False else dev.swipe(x1+1180,1180,x2+1180,1180,420)
    time.sleep(1.3)
else:
    shot(r"D:\代码\phone-remote\_tmp_transfer_hit.png")
    print("  -> 未命中，截图当前屏 _tmp_transfer_hit.png")
