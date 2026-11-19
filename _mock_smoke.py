# -*- coding: utf-8 -*-
"""临时：调试页 MOCK 睡得有点晚卡 冒烟（全程 logcat + 标准回桌面流程 + 40s 轮询）。
用法: python _mock_smoke.py <serial>"""
import sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device
import _alarm_probe as ap
import card_probe
from scenario_birthday import Runner, _unlock_with_retries
import scenario_atomic_mock as am

def main():
    serial = sys.argv[1]
    dev = Device(serial)
    r = Runner(dev)
    dev.log = r.log
    proc, f, lpath = ap.start_logcat(serial, "mock_smoke")
    try:
        dev.shell("am start -n com.transsion.atomicbrain/.debug.Test")
        time.sleep(3)
        nodes = dev.dump()
        target = None
        for n in nodes:
            if (n.rid or "").split("/")[-1] == "btn_mock_early_wakeup_alarm_delay":
                target = n
                break
        if not target:
            print("MOCK button not found")
            return
        print("tap MOCK at", target.bounds, flush=True)
        dev.tap_node(target, 0.8)
        time.sleep(1.0)
        # 标准回桌面：唤醒 + 解锁 + HOME
        am.back_to_desktop(dev, r)
        # 轮询 40 秒
        for i in range(14):
            time.sleep(3)
            try:
                hit = card_probe.find_card_anywhere(dev, ap.STRICT)
                if hit:
                    print("HOME HIT t=%ds text=%r kw=%r" % ((i+1)*3, hit.text, hit.keyword), flush=True)
                    break
                print("  t=%ds home miss" % ((i+1)*3), flush=True)
            except Exception as e:
                print("  t=%ds scan err %s: %s" % ((i+1)*3, type(e).__name__, e), flush=True)
        else:
            hit = None
        if not hit:
            dev.shell("cmd statusbar expand-notifications")
            time.sleep(1.5)
            print("NOTIF:", ap.probe_screen(dev, "mock_notif"), flush=True)
            dev.shell("cmd statusbar collapse")
    finally:
        ap.stop_logcat(proc, f)
    info = ap.save_logcat(lpath)
    print("LOGCAT interesting=%s lines=%s" % (info.get("interesting"), info.get("lines")))
    for ln in (info.get("tail") or [])[-20:]:
        print("  ", ln[:200])

if __name__ == "__main__":
    main()
