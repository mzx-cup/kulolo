# -*- coding: utf-8 -*-
"""回归：火车卡「has cache 死局」自愈。

复现用户报的场景 —— TRAIN_SET 里残留同车次 G3357、且旧行程发车时间在未来
（checkTrain 的「发车超过 1 小时」过期清理永远不成立），然后确认
scenario_train_card 在第二轮自动删短信 + 推 400 天清理 + 重发新短信，把卡出出来。

用两个桩人为制造死局：
  * _fans_rom -> False          让发件人走 10690300（国际线 TrainUtils 管线）
  * _dispatch(CLEAR_TRAIN_CHECK) 空操作，不让那条 mock 通道把残留清掉

跑法（设备需在线、时间会被改动，跑完自动恢复）：
    cd phone-remote && python tools/check_train_deadlock.py [--wait 40]
"""
import argparse
import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import app.devices.fast_clock as fast_clock
import app.scenarios.scenario_train_card as T
from app.devices.phone_ctl import Device
from app.scenarios.scenario_birthday import set_system_datetime
from app.scenarios.scenario_courier import ensure_write_sms, insert_sms


class _PrintRunner:
    """把 Runner 的日志方法重绑到 print，供不进 run() 的辅助函数用。"""

    def log(self, msg, *a, **k):
        print("[log ]", msg)

    def ok(self, msg, *a, **k):
        print("[ok  ]", msg)

    def step(self, msg, *a, **k):
        print("[step]", msg)

    def tick(self, *a, **k):
        pass

    def check(self):
        pass


def seed_residual(dev, r, far_day):
    """写入一条发车时间在未来的 G3357 行程，制造 has cache 的前提。"""
    far_depart = T._target_depart(far_day)
    far_write = far_depart - dt.timedelta(hours=6, minutes=15)
    set_system_datetime(dev, r, far_write.date(), far_write.hour, far_write.minute)
    T._run(dev, "logcat -c")
    insert_sms(dev, r, sender=T.SENDER_NON_FANS,
               body=T._body_for("first", far_day), when=far_write, restricted=True)
    time.sleep(3)
    tail = T._log_tail(dev, "saveTrainData:", 10)
    print("残留行程日志：", [x.split("TAB.")[-1][:110] for x in tail])
    if not any("departTime=" in x for x in tail):
        raise SystemExit("没造出残留行程，先确认设备在线且 WRITE_SMS 权限正常")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=40, help="出卡后盯桌面的秒数（默认 40）")
    args = ap.parse_args()

    dev = Device()
    r = _PrintRunner()
    far_day = T._pick_day(dev, r, 0) + dt.timedelta(days=1)

    print("== ① 清场 + 造远期残留行程 ==")
    T._wipe_train_sms(dev, r)
    T._purge_train_set(dev, r, dt.datetime.now())
    T._fans_rom = lambda d: False
    ensure_write_sms(dev, r)
    seed_residual(dev, r, far_day)

    print("== ② 桩掉 CLEAR_TRAIN_CHECK，强制走自愈 ==")
    real_dispatch = T._dispatch

    def patched(device, data_type, payload="{}"):
        if data_type == "CLEAR_TRAIN_CHECK":
            print("[stub]", "跳过 CLEAR_TRAIN_CHECK")
            return ""
        return real_dispatch(device, data_type, payload)

    T._dispatch = patched

    seen = []
    shots = []

    def emit(e):
        if e.get("t") == "log":
            seen.append(str(e.get("msg", "")))
        elif e.get("t") == "step" and e.get("state") == "ok":
            seen.append(str(e.get("detail", "")))
        elif e.get("t") == "shot":
            shots.append(str(e.get("tag", "")))
        T._cli_emit(e)

    try:
        print("== ③ 跑 run()，预期第 1 轮撞 has cache、第 2 轮自愈出卡 ==")
        res = T.run(dev=dev, emit=emit, kind="first", wait_sec=args.wait)
        print("RESULT:", {k: res.get(k) for k in ("ok", "day", "depart", "trigger")})
        if not res.get("ok"):
            raise SystemExit("自愈失败：卡片未确认")
        wiped = any("收件箱里删掉" in s for s in seen)
        purged = any("TRAIN_SET size=0" in s for s in seen)
        if not (wiped and purged):
            raise SystemExit(
                f"卡片出了，但没走自愈分支（删短信={wiped}，清 TRAIN_SET={purged}）"
                " —— 死局没被复现，这个用例失去意义"
            )
        if not shots:
            raise SystemExit(
                "自愈链路跑通了，但没在桌面盯到火车卡（card_probe 没命中）—— "
                "重跑一次看是不是 dump 偶发失败"
            )
        print(f"PASS：第 1 轮撞 has cache → 删旧短信 → TRAIN_SET 清空 → 重发入库 → 出卡（{shots[0]}）")
    finally:
        T._dispatch = real_dispatch
        print("== ④ 恢复现场 ==")
        T._wipe_train_sms(dev, r)
        T._purge_train_set(dev, r, dt.datetime.now())
        now = dt.datetime.now()
        fast_clock.set_datetime(dev, now.date(), now.hour, now.minute, log=print)
        print("设备时间：", dev.shell("date"))


if __name__ == "__main__":
    main()
