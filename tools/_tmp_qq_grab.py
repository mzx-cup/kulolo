"""一次性：规则命中后逐屏抓 QQ 音乐卡（swipe 是位置参数）。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
import scenario_life_card as m

dev = Device()
PKG = "com.tencent.qqmusic"

dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": [PKG]})
time.sleep(6)
logs = dev.shell("logcat -d | grep -v Athena")
print("sendIntent 10044:",
      any("sendIntent ruleId=10044" in l for l in logs.splitlines()))
for l in logs.splitlines():
    if "10044" in l and ("sendIntent" in l or "conflictGroup" in l or "not match" in l):
        print("  ", l.strip()[:180])

dev.key(3)
time.sleep(2.5)

for page in range(1, 8):
    nodes = dev.dump()
    w = card_probe.find_widget(nodes)
    box = card_probe.card_box(nodes, w)
    texts = card_probe.card_area_texts(nodes, box)
    print(f"第 {page} 屏 box={box} texts={texts}")
    if texts:
        shot = card_probe.save_shot(dev, r"D:\代码\phone-remote", f"_tmp_qqp{page}")
        print(f"   截图 {shot}")
    if box:
        y = (box[1] + box[3]) // 2
        dev.swipe(box[2] - 80, y, box[0] + 80, y, ms=280)
        time.sleep(1.7)
