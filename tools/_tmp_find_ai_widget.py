"""找 AI Suggestions 小部件容器 bounds，从 train_transfer_ride.png 裁出该区域存裁剪图。"""
import sys, subprocess, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from PIL import Image
ADB=r"C:\Program Files\ADB\adb.exe"; SER="ASALE3741B000022"
dev=Device(serial=SER)
try: nodes=dev.dump()
except Exception as e: print("dump err",e); nodes=[]
# 找 AI Suggestions / 智慧建议 容器
for n in nodes:
    t=(getattr(n,"text","") or "")+(getattr(n,"desc","") or "")
    b=getattr(n,"bounds",None)
    if b and re.search(r"AI Suggestions|智慧建议|接驳|出行|G1234|跳转", t):
        print("NODE:", repr(t[:40]), "bounds=", b)
# 打印所有有 bounds 的顶层节点尺寸，帮定位小部件
im=Image.open(r"D:\Users\admin\AppData\Roaming\phone-remote\cards\train_transfer_ride.png")
print("full screenshot size:", im.size)
# 裁上半屏（小部件通常在上半），512x512 圆角留给前端工具
w,h=im.size
crop=im.crop((int(w*0.13), int(h*0.06), int(w*0.87), int(h*0.36)))
crop.save(r"D:\代码\phone-remote\_tmp_transfer_crop.png")
print("cropped upper region -> _tmp_transfer_crop.png", crop.size)
