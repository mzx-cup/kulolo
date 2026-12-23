"""测试事件持久化 + shlex.quote 对 content update 的影响。不改系统时间。"""
import sys, re, shlex, time
sys.path.insert(0, r"D:\代码\phone-remote")
sys.stdout.reconfigure(encoding="utf-8")
from app.devices.phone_ctl import Device

dev = Device()

print("=== 1. content insert 一个测试事件 ===")
out = dev.shell('content insert --uri content://com.android.calendar/events --bind calendar_id:i:1 --bind title:s:TestPersist123 --bind dtstart:l:1763400000000 --bind dtend:l:1763403600000 --bind eventTimezone:s:UTC')
print("insert:", out.strip()[:200])

print("\n=== 2. query 确认事件存在 ===")
out = dev.shell('content query --uri content://com.android.calendar/events --projection _id:title:calendar_id:dtstart')
print(out.strip()[:500])
m = re.search(r'_id=(\d+)', out)
if not m:
    print("!! insert 没有产生事件"); sys.exit(1)
eid = m.group(1)
print(f"Event ID: {eid}")

print("\n=== 3. 用 shlex.quote 做 content update（模拟 update_event） ===")
title = "TestUpdated456"
qtitle = shlex.quote(title)
bind = f"--bind title:s:{qtitle}"
cmd = f'content update --uri content://com.android.calendar/events {bind} --where "_id={eid}"'
print("cmd:", cmd)
out = dev.shell(cmd)
print("update output:", out.strip()[:200])

print("\n=== 4. update 后 query，看标题是否带引号 ===")
out = dev.shell('content query --uri content://com.android.calendar/events --projection _id:title:calendar_id:dtstart')
print(out.strip()[:500])
if "'TestUpdated456'" in out:
    print("BUG: 标题带引号！update_event 的 shlex.quote 会污染 title")
elif "TestUpdated456" in out:
    print("OK: 标题无引号，update_event 引号处理正确")
else:
    print("?: 标题未找到")

print("\n=== 5. content update 不存在的 id（看是否报错） ===")
out = dev.shell('content update --uri content://com.android.calendar/events --bind title:s:Ghost --where "_id=99999"')
print("update ghost output:", out.strip()[:300])

print("\n=== 6. 等10秒再查，看事件是否被删 ===")
time.sleep(10)
out = dev.shell('content query --uri content://com.android.calendar/events --projection _id:title:calendar_id:dtstart')
print(out.strip()[:500])

print("\n=== 7. 清理测试事件 ===")
out = dev.shell(f'content delete --uri content://com.android.calendar/events --where "_id={eid}"')
print("delete:", out.strip()[:100])
