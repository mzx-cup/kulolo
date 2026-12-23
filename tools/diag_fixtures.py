"""诊断重要日 fixture 事件的健康状态（不改系统时间、不跑场景）。

逐个检查 fixtures.json 里登记的事件：
  1. 事件在 CalendarProvider 里是否还存在；
  2. 类型标记（extendedproperties）是否还在；
  3. 标题/日期是否和登记一致；
  4. 实测一次 content update 能否把标题/日期改过去（改完改回来）。

用法：python tools/diag_fixtures.py
"""
from __future__ import annotations

import datetime as dt
import sys

sys.path.insert(0, r"D:\代码\phone-remote")
sys.stdout.reconfigure(encoding="utf-8")

import app.domain.fixtures as fixtures  # noqa: E402
from app.devices.phone_ctl import Device  # noqa: E402

dev = Device()
print(f"设备 {dev.serial}")
print(f"fixtures.json: {fixtures.FIXTURE_FILE}")
print("=" * 70)

data = fixtures._load()
per_dev = data.get("devices", {}).get(dev.serial, {})
if not per_dev:
    print("这台设备没有任何 fixture 登记（fixtures.json 为空或换过机器）。")
    print("→ 首次运行会走日历 UI 建事件，如果 UI 流程挂了就会『创建不上』。")
    sys.exit(0)

today = dt.date.fromisoformat(
    (dev.shell("date '+%Y-%m-%d'") or "").strip())
print(f"设备今天: {today}")
print()

for ev_value, rec in sorted(per_dev.items()):
    eid = int(rec["event_id"])
    print(f"—— {ev_value} —— fixture #{eid}  登记标题={rec.get('title','')!r}")
    ev = fixtures.get_event(dev, eid)
    if not ev:
        print(f"   ✗ 事件 #{eid} 在日历里**不存在**！"
              f" → fast_mode 会退回 UI 重建，但如果 UI 也挂就创建不上")
        continue
    has_type = fixtures.event_has_type(dev, eid, ev_value)
    print(f"   事件标题={ev.get('title','')!r}  allDay={ev.get('allDay','')}"
          f"  dtstart={ev.get('dtstart','')}  dtend={ev.get('dtend','')}"
          f"  duration={ev.get('duration','')}")
    if ev_value != "none" and not has_type:
        print(f"   ✗ 类型标记「{ev_value}」**丢失**！"
              f" → event_has_type 会清 fixture 重走 seed")
    else:
        print(f"   ✓ 类型标记 OK")

    # 实测一次 content update（改一个临时标题再改回来）
    orig_title = ev.get("title", "")
    test_title = "DiagTest123"
    test_day = today + dt.timedelta(days=3)
    ok = fixtures.update_event(dev, ev, test_title, test_day)
    print(f"   content update 测试: {'✓ 成功' if ok else '✗ 失败'}"
          f"（改标题→{test_title!r} 日期→{test_day}）")
    if not ok:
        # 再看一眼 update 原始输出
        import shlex
        qtitle = shlex.quote(test_title)
        dtstart = fixtures._date_to_utc_ms(test_day)
        cmd = (f'content update --uri {fixtures.EVENTS_URI}'
               f' --bind title:s:{qtitle} --bind dtstart:l:{dtstart}'
               f' --where "_id={eid}"')
        raw = dev.shell(cmd)
        print(f"   原始输出: {raw.strip()[:200]!r}")
    # 改回来
    if orig_title:
        fixtures.update_event(dev, ev, orig_title, today + dt.timedelta(days=1))
    print()
