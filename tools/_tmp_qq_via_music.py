"""一次性：QQ 音乐改用通用音乐卡规则 10043（intent=AITIPS_Music_Recent），看 TACS 认不认。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

import card_probe
from phone_ctl import Device
import scenario_life_card as m

dev = Device()

dev.shell("pm clear com.transsion.atomicbrain >/dev/null")
time.sleep(9)
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(9)

logs = dev.shell("logcat -d | grep -v Athena")
print("=== 10043 判定 ===")
for l in logs.splitlines():
    if "10043" in l and ("not match" in l or "match:sb" in l or "sendIntent" in l):
        print("  ", l.strip()[:200])
print("\n=== TACS ===")
for l in logs.splitlines():
    if "intentId=transsion.intent.aitips" in l or "AITIPS_Music_Recent" in l:
        print("  ", l.strip()[:200])

dev.key(3)
time.sleep(3)
nodes = dev.dump()
w = card_probe.find_widget(nodes)
box = card_probe.card_box(nodes, w) if w else None
print("\nwidget:", w, "box:", box)
print("texts:", card_probe.card_area_texts(nodes, box) if box else [])
if box:
    shot = card_probe.save_shot(dev, r"D:\代码\phone-remote", "_tmp_qq_music_recent")
    print("截图:", shot)
