"""Set mock country CN + test env on CloudActivity (robust)."""
from __future__ import annotations

import time

from phone_ctl import Device

SERIAL = "ASALE3741B000022"

d = Device(serial=SERIAL)
d.shell("am start -n com.example.tpk.client/.CloudActivity")
time.sleep(2.0)

# 1) env -> test
n = d.find(rid="rb_test")
if n:
    d.tap_node(n)
    time.sleep(0.6)
    print("env -> test")

# 2) mock country
n = d.find(rid="et_mock_country")
if not n:
    raise SystemExit("et_mock_country missing")
d.tap_node(n)
time.sleep(1.0)

# keyboard privacy dialog may appear; click the blue confirm button by bounds
for txt in ("同意并继续", "同意"):
    try:
        nb = d.find(text=txt)
    except Exception:
        continue
    d.tap_node(nb)
    time.sleep(0.8)
    print("dismissed", txt)
    n = d.find(rid="et_mock_country")
    d.tap_node(n)
    time.sleep(0.8)
    break

d.shell("input keyevent KEYCODE_MOVE_END")
for _ in range(12):
    d.shell("input keyevent KEYCODE_DEL")
d.input_text("CN")
time.sleep(0.6)

cur = d.find(rid="et_mock_country")
print("field:", repr(cur.text) if cur else "?")

b = d.find(rid="btn_save_dev_options")
if b:
    d.tap_node(b)
    time.sleep(1.5)
    print("saved")

out = d.shell("logcat -d -t 500 | grep -iE 'mockCountryCode|ATOMIC_HOST'")
print(out[-600:] if out.strip() else "(no log)")
