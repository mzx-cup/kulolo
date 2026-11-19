# -*- coding: utf-8 -*-
"""D3 转换实验（临时）：验证真实息屏/亮屏/解锁转换能否让窗口数据写入 screen/screenLock 键。

背景：所有失败轮的 Memory_Window_Data_Raw summary 都缺 screen/screenLock 键，
isCurrentWindowUnlockScreenActive 恒 duration=0 endState=false。
D3 = 设备时间拨到 00:08 → 真实息屏 8 秒 → 亮屏解锁（窗口内产生真实转换）→
拨到 00:09:40 等 00:10 边界 flush → 检查 [00:00,00:10) 窗口 summary 有无这两个键。
"""
import subprocess
import sys
import os
import time
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from phone_ctl import Device
from scenario_birthday import Runner
import scenario_birthday as sb

SERIAL = "4426831000001993"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_alarm_logs", "d3_trans_full.log")


def main():
    dev = Device(SERIAL)
    r = Runner(dev)
    dev.log = r.log

    f = open(LOG, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(["adb", "-s", SERIAL, "logcat", "-v", "time"],
                            stdout=f, stderr=subprocess.STDOUT)
    try:
        # 拨到 11-26 00:08（小步前进，减小跳变污染）
        sb.set_system_datetime(dev, r, datetime.date(2026, 11, 26), 0, 8)
        time.sleep(2)
        dev.stayon(True)
        print("== transitions: off 8s -> on -> unlock", flush=True)
        dev.key(223)          # 熄屏
        time.sleep(8)
        dev.key(224)          # 亮屏
        time.sleep(2)
        sb._unlock_with_retries(dev, r, 3)
        time.sleep(10)
        print("device:", dev.shell("date").strip(), flush=True)
        # 拨到 00:09:40，等 00:10:00 边界 flush
        sb.set_system_datetime(dev, r, datetime.date(2026, 11, 26), 0, 9)
        time.sleep(1)
        dev.shell("cmd alarm set-time 2026-11-26T00:09:40")
        print("waiting for 00:10 boundary flush ...", flush=True)
        time.sleep(45)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        f.close()

    # 打印全部窗口 summary
    hits = 0
    with open(LOG, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "Memory_Window_Data_Raw" in line and "IAtomicServiceTrackImpl" in line:
                s = line.find("summary=")
                w = line.find("windowStartTime=")
                print("---", line[:22].strip())
                print(line[w:w + 60].strip())
                print(line[s:w].strip()[:1000])
                hits += 1
    print("window bundles:", hits, flush=True)


if __name__ == "__main__":
    main()
