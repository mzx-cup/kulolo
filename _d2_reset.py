# -*- coding: utf-8 -*-
"""D2 复位实验（临时）：把设备时钟拉回真实时间 + 重启 atomicbrain + 跑单轮诊断。

背景：2027-02-24 深未来时钟下 Memory_Window_Data_Raw 写入静默、
isCurrentWindowUnlockScreenActive 恒 duration=0 endState=false（12 轮 0 出卡）；
成功单轮发生在近未来(2026-12-16)且 atomicbrain 进程状态未被多次跳变污染。
D2 = 时钟复位 + force-stop atomicbrain（追踪器内存态清零）+ warmup=10 shift=7
（day=2026-11-25，跳变幅度 +6.9d 与成功单轮一致）。

idx 用 99 避免与批测 r01_a_full.log / 截图同名覆盖。
"""
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from phone_ctl import Device
from scenario_birthday import Runner
import scenario_birthday as sb
import _alarm_probe as ap

SERIAL = "4426831000001993"


def main():
    dev = Device(SERIAL)
    r = Runner(dev)
    dev.log = r.log

    now = datetime.datetime.now()
    target_dt = now + datetime.timedelta(minutes=3)
    print("real now:", now, "-> set device:", target_dt, flush=True)
    sb.set_system_datetime(dev, r, target_dt.date(), target_dt.hour, target_dt.minute)
    time.sleep(1)
    print("device after reset:", sb.device_date(dev), "|",
          dev.shell("date").strip(), flush=True)

    print("force-stop atomicbrain ...", flush=True)
    dev.shell("am force-stop com.transsion.atomicbrain")
    time.sleep(12)
    pid = (dev.shell("pidof com.transsion.atomicbrain") or "").strip()
    print("pid after force-stop:", pid or "(none)", flush=True)
    if not pid:
        print("respawn failed, wake via debug activity", flush=True)
        dev.shell("am start -n com.transsion.atomicbrain/.debug.Test")
        time.sleep(6)
        dev.shell("input keyevent 3")
        time.sleep(4)
        pid = (dev.shell("pidof com.transsion.atomicbrain") or "").strip()
        print("pid after wake:", pid or "(none)", flush=True)

    rec = ap.run_round(dev, r, 99, 10, 7, SERIAL, "a")
    print("RESULT " + json.dumps(rec, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
