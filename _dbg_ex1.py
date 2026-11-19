"""调试1：在 X6765 上直投 buddy EXERCISE_SYNC 卡，看渲染出什么、字段认哪些。"""
from __future__ import annotations
import sys, time
sys.path.insert(0, r"D:\代码\phone-remote")
from phone_ctl import Device, UiError
from scenario_birthday import Runner
import card_inject

SERIAL = "ASALE3741B000022"
INTENT = "transsion.intent.buddy.EXERCISE_SYNC"

def main():
    dev = Device(serial=SERIAL)
    r = Runner(dev, None)
    dev.log = r.log
    print("== focus ==", dev.focus())
    print("== lang ==", card_inject.device_lang(dev))
    r.step("clear_atomic")
    card_inject.clear_atomic(dev, r)

    # 一份尽量全的渲染字段（buddy suggestion_* + 运动域字段）
    data = {
        "suggestion_title": "运动达标",
        "suggestion_subTitle": "今日消耗 128 千卡",
        "suggestion_secondary_title": "3200 步",
        "suggestion_secondary_subTitle": "连续运动 12 天",
        "calories": "128",
        "kcal": "128",
        "current_step": "3200",
        "total_steps": "8000",
        "stepsByHour": "3200",
        "sportDuration": "25",
        "exerciseDays": "12",
        "sportDate": "2026-11-18",
        "sport_type": "1",
        "scene_type": "WALKING",
    }
    r.step("inject EXERCISE_SYNC")
    out = card_inject.inject(dev, r, INTENT, data, tag="ex")
    print("== dispatch out ==", out)
    print("== dispatch_ok ==", card_inject.dispatch_ok(out))
    time.sleep(3)
    print("== tacs tail ==")
    print(card_inject.tacs_tail(dev, INTENT, 6))
    dev.key(card_inject.KEY_HOME)
    time.sleep(2.5)
    # dump 看文本
    try:
        nodes = dev.dump()
        for n in nodes:
            t = (n.text or "").strip()
            if t:
                print("TXT:", repr(t), "|", n.cls.split('.')[-1], n.short_id, n.bounds)
    except Exception as e:
        print("dump err", e)
    dev.screencap(r"D:\代码\.dsh-tmp\_ex_dbg1.png")
    print("shot -> D:\\代码\\.dsh-tmp\\_ex_dbg1.png")

if __name__ == "__main__":
    main()
