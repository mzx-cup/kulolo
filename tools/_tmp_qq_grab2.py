"""一次性：清 brain → 立刻发事件 → 逐屏抓 QQ 音乐卡（每轮只清 brain，不动 launcher）。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"

print("pm clear brain ...", dev.shell("pm clear com.transsion.atomicbrain").strip())
time.sleep(9)
print("brain pid:", dev.shell("pidof com.transsion.atomicbrain").strip())

dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
time.sleep(6)
logs = dev.shell("logcat -d | grep -v Athena")
matched = any("sendIntent ruleId=10044" in l for l in logs.splitlines())
print("matched:", matched)
for l in logs.splitlines():
    if "10044" in l or "DayCountAbility" in l:
        print("  ", l.strip()[:190])

dev.key(3)
time.sleep(3)

for page in range(1, 8):
    nodes = dev.dump()
    w = card_probe.find_widget(nodes)
    box = card_probe.card_box(nodes, w) if w else None
    texts = card_probe.card_area_texts(nodes, box) if box else []
    print(f"第 {page} 屏 box={box} texts={texts}")
    if texts:
        shot = card_probe.save_shot(dev, r"D:\代码\phone-remote", f"_tmp_qqp{page}")
        print(f"   截图 {shot}")
    if box:
        y = (box[1] + box[3]) // 2
        dev.swipe(box[2] - 80, y, box[0] + 80, y, ms=280)
        time.sleep(1.7)
    else:
        break
