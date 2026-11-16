"""定位 AI Suggestions 小部件容器 bounds（找带 'AI Suggestions' 文本或其父容器），从 train_transfer_ride.png 裁出。"""
import sys, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
from PIL import Image
dev=Device(serial="ASALE3741B000022")
nodes=dev.dump()
print("节点数:", len(nodes))
# 找 AI Suggestions 文本节点 + 含 suggest/card/widget 的容器
for i,n in enumerate(nodes):
    t=(getattr(n,"text","") or "").strip()
    d=(getattr(n,"desc","") or "").strip()
    b=getattr(n,"bounds",None)
    cls=(getattr(n,"cls","") or "")
    if b and re.search(r"AI Suggestions|智慧建议|建议|接驳|出行|跳转|G1234|G3357|重庆|成都", t+d):
        print(f"  [{i}] {cls[-22:]} { (t or d)[:28]!r} {b}")
# 打印所有 bounds 里 y<1000 的大容器（小部件在上半屏）
print("--- 上半屏容器 (y1<1000, 宽>600) ---")
for i,n in enumerate(nodes):
    b=getattr(n,"bounds",None)
    cls=(getattr(n,"cls","") or "")
    if b:
        x1,y1,x2,y2=b
        if y1<1000 and (x2-x1)>600 and (y2-y1)>150:
            t=(getattr(n,"text","") or "").strip()[:20]
            print(f"  [{i}] {cls[-22:]} {t!r} {b}")
