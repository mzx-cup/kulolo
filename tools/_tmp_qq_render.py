"""一次性：看 10044 命中后卡片到底有没有被渲染（widget 服务侧日志）。"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, r"D:\代码\phone-remote")

from phone_ctl import Device
import scenario_life_card as m

dev = Device()
dev.shell("logcat -c")
m._dispatch(dev, "AppSuggestEvent", {"app_list": ["com.tencent.qqmusic"]})
time.sleep(6)

keys = ("10044", "music_recommend", "Widget", "widget", "QqMusic", "QQMusic",
        "qqmusic", "TipScene", "AtomicService", "card")
raw = dev.shell("logcat -d | grep -v Athena | tail -400")
for line in raw.splitlines():
    if any(k in line for k in keys):
        print(line.strip()[:250])
