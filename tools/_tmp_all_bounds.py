"""列所有带 bounds 的节点，定位 AI Suggestions 小部件区域（卡片 2*2）。"""
import sys, re
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
dev=Device(serial=SER) if False else Device(serial="ASALE3741B000022")
nodes=dev.dump()
print("节点总数:", len(nodes))
for n in nodes:
    t=(getattr(n,"text","") or "").strip()
    d=(getattr(n,"desc","") or "").strip()
    b=getattr(n,"bounds",None)
    cls=getattr(n,"cls","") or ""
    if b and (t or d or "suggest" in cls.lower() or "widget" in cls.lower() or "card" in cls.lower()):
        label=(t or d)[:30]
        print(f"  [{cls[-24:]:24}] {label!r:32} {b}")
