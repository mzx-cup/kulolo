"""火车卡真机验证：短信 -> 解析 -> 入库 -> 发车前 6 小时整分触发主卡。

关键（反编译结论）：
  TrainUtils.checkTrain() 由 EventManager.onBusEvent(TimeTickEvent) 每分钟驱动，
  命中条件是把 (departMs - 6h) 按 "yyyy-MM-dd HH_mm" 格式化后与当前分钟字符串相等；
  另有 4h -> sendGateTrainIntent、3h(非 fans) -> sendIndiaTrainIntent、15min -> sendSeatTrainIntent。
  checkTrain 的放行条件 v13 = IS_FANS_ROM || FANS_SENDER_SET.contains(senderId)，
  而 TrainUtils.init() 里硬编码 FANS_SENDER_SET.add("12306")，所以 12306 短信不该被 ROM 挡住。

用法：python tools\_tmp_train_probe3.py [HH:MM]   （默认 12:40，即 18:40 发车前 6 小时）
"""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
import time

ADB = r"C:\Program Files\ADB\adb.exe"
SERIAL = "ASALE3741B000022"

MAIN_TEXT = ("【12306】莓兔冻购票成功，10月26日G3357次06车11C二等座，"
             "重庆北站18:40开往成都东站。铁警提示与详情: s.12306.cn/s/y/CFshrT")


def sh(cmd: str, timeout: int = 60) -> str:
    p = subprocess.run([ADB, "-s", SERIAL, "shell", cmd],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return (p.stdout or "") + (p.stderr or "")


def set_time(day: str, hh: int, mm: int) -> str:
    """用 cmd alarm set-time 直接设时间。"""
    tz = "+0800"
    base = dt.datetime.strptime(day, "%Y-%m-%d").replace(hour=hh, minute=mm, second=5)
    off = dt.timedelta(hours=8)
    epoch = int((base - off).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    return sh(f"cmd alarm set-time {epoch}")


def insert_sms(body: str, sender: str = "12306") -> str:
    esc = body.replace(":", "\\:").replace("'", "''")
    when = int(time.time() * 1000)
    cmd = (f"am broadcast -a android.intent.action.PROVIDE_SMS --es sender '{sender}' "
           f"--es body '{esc}' --es when '{when}' --bind 'restricted:i:0'")
    out = sh(cmd)
    return out.strip()[-400:]


def logs(pattern: str = "Train|SmsExtract|SmsRegex|SmsDataPercept|TimeTick") -> list[str]:
    out = sh(f"logcat -d | grep -E '{pattern}' | grep -v Athena | tail -200")
    return [ln for ln in out.splitlines() if ln.strip()]


def widget() -> None:
    sh("input keyevent KEYCODE_HOME")
    time.sleep(1.5)
    sys.path.insert(0, r"D:\代码\phone-remote")
    import card_probe  # noqa: E402
    from phone_ctl import Device  # noqa: E402

    d = Device(serial=SERIAL)
    nodes = d.dump()
    box = card_probe.find_widget(nodes)
    texts = card_probe.card_area_texts(nodes, box) if box else []
    print(f"widget box={box} texts={texts}")


def main() -> None:
    hh, mm = 12, 40
    if len(sys.argv) > 1:
        hh, mm = (int(x) for x in sys.argv[1].split(":"))
    day = "2026-10-26"
    print("== 1) 授予 WRITE_SMS ==")
    print(sh("appops set com.android.shell WRITE_SMS allow").strip())
    print("== 2) 先把时间设到发车前 6h 之前（12:25）==")
    print(set_time(day, 12, 25), sh("date"))
    sh("logcat -c")
    print("== 3) 写入 12306 短信 ==")
    print(insert_sms(MAIN_TEXT))
    time.sleep(18)
    print("---- 解析阶段日志 ----")
    for ln in logs():
        if "12306" in ln or "Sms" in ln or "Train" in ln:
            print("  ", ln[:220])
        elif "SmsExtract" in ln:
            print("  ", ln[:220])
    print("== 4) 把时间设到发车前 6 小时的整分 ==")
    print(set_time(day, hh, mm), sh("date"))
    sh("logcat -c")
    print("   等待 75 秒收集 TimeTick ...")
    time.sleep(75)
    print("---- 触发阶段日志 ----")
    hits = [ln for ln in logs("TrainUtils|TrainChinaUtils")
            if "Train" in ln]
    if not hits:
        print("   （没有任何 Train* 日志）")
    for ln in hits:
        print("  ", ln[:240])
    print("== 5) 回桌面看小部件 ==")
    widget()


if __name__ == "__main__":
    main()
