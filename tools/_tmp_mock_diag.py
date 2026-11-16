"""诊断 mock 分发为何不通：查 RuleMockService 声明、启动 App、试 start-service。"""
import sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device

SERIAL = "ASALE3741B000022"
dev = Device(serial=SERIAL)

print("=== 1. com.example.tpk.client 包信息 ===")
print(dev.shell("pm list packages | grep -i tpk").strip())
print("--- path ---")
print(dev.shell("pm path com.example.tpk.client").strip())

print("\n=== 2. RuleMockService 是否声明 ===")
print(dev.shell("dumpsys package com.example.tpk.client | grep -i -A1 RuleMock").strip()[:600])

print("\n=== 3. 先拉起 App（MainActivity）===")
print(dev.shell("monkey -p com.example.tpk.client -c android.intent.category.LAUNCHER 1").strip()[-150:])
time.sleep(4)
print("pidof:", dev.shell("pidof com.example.tpk.client").strip())

print("\n=== 4. 试 start-service（不带 foreground）===")
print(dev.shell("am start-foreground-service --user 0 -n com.example.tpk.client/.RuleMockService -a 'core.intent.action.DISPATCH_EVENT' --es data_type 'AppSuggestEvent' --es action_type 'listener' --es json_data '{\"app_list\":[\"com.autonavi.minimap\"]}'").strip()[:200])

time.sleep(3)
print("\n=== 5. logcat 找 mock 分发 ===")
out = dev.shell("logcat -d -t 800")
for l in out.splitlines():
    if any(k in l for k in ["handleListenerData", "createTestEvent", "RuleMock", "RuleActionHandler", "RuleMockProvider", "call method=", "DISPATCH_EVENT"]):
        print("  ", l[-120:])
print("(以上为 mock 分发日志，空则不可达)")
