# -*- coding: utf-8 -*-
"""真实链路（real）触发成功率压测（临时脚本）。

用法：python _rate_test.py <serial> <n> [wait_sec]

每轮：logcat -c → 唤醒解锁 → st.run(wait_sec=...)（只走真实链路）→ 记录 triggered /
UI 命中文案 / logcat 旁证（traffic_card_dispatched）/ 截图 → 打印一行 RESULT JSON。
最后打印 SUMMARY。

注：直投 direct / 调试页 MOCK 两条触发路径已删除（用户 m00239），本脚本只测 real。
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scenario_smart_traffic as st
from phone_ctl import Device
from scenario_birthday import Runner

SERIAL = sys.argv[1]
N = int(sys.argv[2])
WAIT = int(sys.argv[3]) if len(sys.argv) > 3 else 90
METHOD = "real"

SHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_rate_shots")
os.makedirs(SHOT_DIR, exist_ok=True)

dev = Device(SERIAL)
wake_r = Runner(dev)

res = []
for i in range(N):
    t0 = time.time()
    try:
        dev.shell("logcat -c")
    except Exception:
        pass
    try:
        st._ensure_awake(dev, wake_r)
    except Exception as e:
        print(f"WAKE-FAIL {type(e).__name__}: {e}", flush=True)
    card_text = None
    err = ""
    try:
        out = st.run(dev, wait_sec=WAIT)
        triggered = bool(out.get("triggered"))
        card_text = out.get("card_text")
    except Exception as e:
        triggered = False
        err = f"{type(e).__name__}: {e}"
    ui_hit = bool(card_text) and not str(card_text).startswith("已触发")
    try:
        logcat_hit = bool(st.traffic_card_dispatched(dev))
    except Exception:
        logcat_hit = False
    shot = ""
    try:
        png = dev.screenshot_png()
        shot = os.path.join(SHOT_DIR, f"{METHOD}_{i + 1:02d}.png")
        with open(shot, "wb") as f:
            f.write(png)
    except Exception as e:
        shot = f"shot-fail: {e}"
    rec = {
        "round": i + 1,
        "method": METHOD,
        "triggered": triggered,
        "ui_hit": ui_hit,
        "card_text": (card_text or "")[:120],
        "logcat_hit": logcat_hit,
        "sec": round(time.time() - t0, 1),
        "err": err[:300],
        "shot": shot,
    }
    print("RESULT " + json.dumps(rec, ensure_ascii=False), flush=True)
    res.append(rec)

ok = sum(1 for x in res if x["triggered"])
ui = sum(1 for x in res if x["ui_hit"])
print("SUMMARY " + json.dumps(
    {"method": METHOD, "n": N, "triggered": ok, "ui_hit": ui,
     "rate": round(ok / N * 100, 1), "ui_rate": round(ui / N * 100, 1)},
    ensure_ascii=False), flush=True)