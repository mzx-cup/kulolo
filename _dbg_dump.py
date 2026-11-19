# -*- coding: utf-8 -*-
"""临时：dump atomicbrain 调试页 + 点按钮后复 dump。用法: python _dbg_dump.py <serial> [tap_rid]"""
import sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device

def main():
    serial = sys.argv[1]
    tap_rid = sys.argv[2] if len(sys.argv) > 2 else ""
    dev = Device(serial)
    dev.shell("am", "start", "-n", "com.transsion.atomicbrain/.debug.Test")
    time.sleep(3)
    nodes = dev.dump()
    def show(nodes, tag):
        print("=== %s (%d nodes) ===" % (tag, len(nodes)))
        for n in nodes:
            rid = (n.rid or "").split("/")[-1]
            if rid.startswith("btn_") or rid.startswith("text_") or "rule" in (n.text or "").lower() or "规则" in (n.text or ""):
                print("rid=%s cls=%s text=%r bounds=%s" % (rid, n.cls, (n.text or "")[:300], n.bounds))
    show(nodes, "before")
    if tap_rid:
        target = None
        for n in nodes:
            rid = (n.rid or "").split("/")[-1]
            if rid == tap_rid:
                target = n
                break
        if not target:
            print("!! %s not found" % tap_rid)
            return
        x = (target.bounds[0] + target.bounds[2]) // 2
        y = (target.bounds[1] + target.bounds[3]) // 2
        print("-- tap %s at (%d,%d)" % (tap_rid, x, y))
        dev.shell("input", "tap", str(x), str(y))
        time.sleep(5)
        nodes2 = dev.dump()
        show(nodes2, "after")
        for n in nodes2:
            t = n.text or ""
            if len(t) > 40 and ("{" in t or "rule" in t.lower() or "规则" in t):
                print("LONGTEXT rid=%s text=%r" % ((n.rid or "").split("/")[-1], t[:2000]))

if __name__ == "__main__":
    main()
