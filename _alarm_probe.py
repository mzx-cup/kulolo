# -*- coding: utf-8 -*-
"""wake_alarm_delay（起床闹钟延迟卡）真实触发诊断/压测（临时脚本）v3。

用法：python _alarm_probe.py <serial> [rounds] [--warmup N] [--shift N] [--mode a|b]

v3 依据 12-09 干净轮日志（_alarm_logs/r01_full.log）改配方：
  - 规则在 23:40 slot 触发评估（TAB.SleepLateMatchHelper.isLateSleep
    / isCurrentWindowUnlockScreenActive: duration=… endState=…），
    检查的是**上一个 10 分钟窗口 [23:30,23:40) 是否有解锁+亮屏活跃使用**。
    旧流程 23:39 息屏 60 秒 → duration=0 endState=false → "screen not active" 不出卡。
  - mode a（默认）：23:33 起解锁+亮屏保持活跃到 23:40:30+，直接等 23:40 评估出卡。
  - mode b（对照 QA 原配方）：活跃到 23:38:50 → 息屏 → 23:40 亮屏看卡。
每轮：清历史闹钟 → （可选推日期）→ 断网 → 22:00 预热 N 分钟 → 建 04:01 每日闹钟
→ 按 mode 保持活跃/息屏 → 锁屏/桌面轮播/通知栏检测 → 恢复网络 → 存 logcat。
每行 RESULT JSON，最后 SUMMARY。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scenario_alarm as sa
import scenario_birthday as sb
import card_probe
from phone_ctl import Device
from scenario_birthday import Runner

# 严格关键词：不用裸「闹钟 / alarm」，防止通知栏里普通闹钟通知误报
STRICT = ("延后", "睡得有点晚", "起床闹钟延迟", "snooze", "delay",
          "تأجيل", "تأخير", "غفوة")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = os.path.join(HERE, "_alarm_shots")
LOG_DIR = os.path.join(HERE, "_alarm_logs")
os.makedirs(SHOT_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

ACTIVE_FROM = (23, 33)      # 活跃窗口起点（计入 [23:30,23:40) 窗口）
ACTIVE_HOLD_SEC = 450      # mode a：保持活跃到 23:40:30
SLEEP_AT_SEC = 350         # mode b：活跃 350 秒后息屏（23:38:50）
WAKE_AFTER_SEC = 75        # mode b：息屏 75 秒后亮屏（23:40:05）


def all_texts(nodes):
    out = []
    for n in nodes:
        t = (n.text or "").strip() or (n.desc or "").strip()
        if t and t not in out:
            out.append(t)
    return out


def match_strict(texts):
    for t in texts:
        low = t.lower()
        for k in STRICT:
            if k.lower() in low:
                return t, k
    return None


def shot(dev, name):
    try:
        png = dev.screenshot_png()
        path = os.path.join(SHOT_DIR, name + ".png")
        with open(path, "wb") as f:
            f.write(png)
        return path
    except Exception as e:
        return "shot-fail: %s" % e


def probe_screen(dev, tag):
    """当前屏：控件树严格关键词检测 + 截图。返回 dict。"""
    res = {"tag": tag, "hit": False, "text": "", "keyword": "", "texts": [], "shot": ""}
    try:
        nodes = dev.dump()
        texts = all_texts(nodes)
        res["texts"] = texts[:25]
        m = match_strict(texts)
        if m:
            res["hit"] = True
            res["text"], res["keyword"] = m[0][:120], m[1]
            for n in nodes:
                t = ((n.text or "").strip() or (n.desc or "").strip())
                if t == m[0]:
                    res["node_box"] = list(n.bounds)
                    break
            try:
                cb = card_probe.lock_card_box(nodes)
                if cb:
                    res["card_box"] = list(cb)
            except Exception:
                pass
        res["shot"] = shot(dev, tag)
    except Exception as e:
        res["err"] = "%s: %s" % (type(e).__name__, e)
    return res


def start_logcat(serial, name):
    """全程连续抓 logcat 到文件（不能用 -d -t 尾窗：亮屏突发日志会把窗口刷爆）。"""
    path = os.path.join(LOG_DIR, name + "_full.log")
    f = open(path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        ["adb", "-s", serial, "logcat", "-v", "time"],
        stdout=f, stderr=subprocess.STDOUT)
    return proc, f, path


def stop_logcat(proc, f):
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        pass
    try:
        f.close()
    except Exception:
        pass


def save_logcat(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            log = f.read()
    except Exception as e:
        return "logcat-fail: %s" % e
    pat = re.compile(r"RuleManager|ruleId|isRuleMatch|isTodayChecked|Aitips|AITIPS|"
                     r"SleepLateMatchHelper|StayUp|isLateSleep|UnlockScreenActive|"
                     r"GeminiFuncHelper|ClockControlIntent|ClockDataProvider|"
                     r"loadView|TPK|snooze|alarm_delay|Wakeup_alarm_delay", re.I)
    hits = [ln for ln in log.splitlines() if pat.search(ln)]
    return {"path": path, "lines": len(log.splitlines()), "interesting": len(hits),
            "tail": hits[-40:]}


def keep_awake(dev, sec, tag=""):
    """保持亮屏活跃 sec 秒（stayon + 周期 KEYCODE_WAKEUP 防意外息屏）。"""
    dev.stayon(True)
    end = time.time() + sec
    while time.time() < end:
        try:
            dev.key(224)
        except Exception:
            pass
        time.sleep(20)
        print("  ...%s active %ds left" % (tag, int(end - time.time())), flush=True)


def run_round(dev, r, idx, warmup, shift, serial, mode):
    t0 = time.time()
    rec = {"round": idx, "mode": mode, "lock": None, "home": None, "notif": None,
           "triggered": False, "where": "", "text": "", "keyword": "",
           "alarm": "", "sec": 0.0, "err": ""}
    lc = start_logcat(serial, "r%02d_%s" % (idx, mode))
    try:
        dev.shell("pm clear com.transsion.deskclock")
        day = sa._next_wednesday(sb.device_date(dev))
        if shift:
            day = day + __import__("datetime").timedelta(days=shift)
        rec["day"] = str(day)

        sb.disconnect_network(dev, r)
        try:
            sa._warm_up(dev, r, day, warmup)
            rec["alarm"] = sa._set_daily_alarm(dev, r, sa.ALARM_HOUR, sa.ALARM_MINUTE)

            # 23:33 起进入活跃窗口（计入 [23:30,23:40)）
            sb.set_system_datetime(dev, r, day, ACTIVE_FROM[0], ACTIVE_FROM[1])
            dev.stayon(True)
            sb._unlock_with_retries(dev, r, 3)
            dev.stayon(True)
            time.sleep(0.8)
            sb.ensure_home_before_confirm(dev, r)

            if mode == "a":
                # 活跃到 23:40:30+，让 23:40 slot 评估看到 endState=true
                keep_awake(dev, ACTIVE_HOLD_SEC, "hold")
            elif mode == "c":
                # 窗口内做一次息屏/亮屏/解锁循环：产生 screen_status 原始记录，
                # 让 [23:30,23:40) 窗口桶写入 screen/screenLock 域——没有记录时
                # isCurrentWindowUnlockScreenActive 恒 duration=0 endState=false
                # （mode a 全程亮屏无转换 = 0 记录 = 不出卡的根因）。
                # 循环后保持解锁亮屏活跃到 23:40:30，保证窗口末态 active。
                dev.stayon(False)
                time.sleep(0.3)
                dev.key(223)          # 息屏 → screen_status 记录
                time.sleep(8)
                dev.key(224)          # 亮屏 → screen_status 记录
                time.sleep(2)
                dev.stayon(True)
                sb._unlock_with_retries(dev, r, 3)   # 解锁 → screenLock=0 + screenUnlockCount
                time.sleep(8)         # 等感知记录落桶（实测延迟 2~6 秒）
                keep_awake(dev, ACTIVE_HOLD_SEC - 26, "hold")
            else:
                # mode b：活跃到 23:38:50 → 息屏 → 23:40:05 亮屏（QA 原配方+前置活跃）
                keep_awake(dev, SLEEP_AT_SEC, "pre")
                dev.stayon(False)
                time.sleep(0.3)
                dev.key(223)
                time.sleep(WAKE_AFTER_SEC)
                dev.key(224)
                time.sleep(1.2)
                dev.stayon(True)
                time.sleep(3.0)

            # ① 锁屏
            rec["lock"] = probe_screen(dev, "r%02d_lock" % idx)
            # 解锁回桌面
            sb._unlock_with_retries(dev, r, 3)
            dev.stayon(True)
            time.sleep(0.8)
            sb.ensure_home_before_confirm(dev, r)
            # ② 桌面智慧建议轮播（翻满）
            try:
                hit = card_probe.find_card_anywhere(dev, STRICT)
                if hit:
                    rec["home"] = {"hit": True, "text": hit.text[:120],
                                   "keyword": hit.keyword, "index": hit.index,
                                   "box": list(hit.box) if hit.box else None,
                                   "shot": shot(dev, "r%02d_home" % idx)}
                else:
                    rec["home"] = {"hit": False, "shot": shot(dev, "r%02d_home" % idx)}
            except Exception as e:
                rec["home"] = {"hit": False, "err": "%s: %s" % (type(e).__name__, e)}
            # ③ 通知栏
            try:
                dev.shell("cmd statusbar expand-notifications")
                time.sleep(1.5)
                rec["notif"] = probe_screen(dev, "r%02d_notif" % idx)
                dev.shell("cmd statusbar collapse")
                time.sleep(0.4)
            except Exception as e:
                rec["notif"] = {"hit": False, "err": "%s: %s" % (type(e).__name__, e)}
        finally:
            try:
                sb.restore_network(dev, r)
            except Exception:
                pass

        for place in ("lock", "home", "notif"):
            p = rec.get(place) or {}
            if p.get("hit"):
                rec["triggered"] = True
                rec["where"] = place
                rec["text"] = p.get("text", "")
                rec["keyword"] = p.get("keyword", "")
                break
    except Exception as e:
        rec["err"] = "%s: %s" % (type(e).__name__, e)
    finally:
        stop_logcat(lc[0], lc[1])
    rec["sec"] = round(time.time() - t0, 1)
    rec["logcat"] = save_logcat(lc[2])
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("serial")
    ap.add_argument("rounds", nargs="?", type=int, default=1)
    ap.add_argument("--warmup", type=int, default=10)
    ap.add_argument("--shift", type=int, default=0,
                    help="每轮结束把日期往后推 N 天（防当日计数类频控）")
    ap.add_argument("--mode", choices=["a", "b", "c"], default="c",
                    help="a=活跃到 23:40:30（新配方） b=活跃后息屏再亮屏（QA 原配方）")
    args = ap.parse_args()

    dev = Device(args.serial)
    r = Runner(dev)
    dev.log = r.log

    res = []
    for i in range(args.rounds):
        print("=== round %d/%d (warmup=%d mode=%s) ===" % (
            i + 1, args.rounds, args.warmup, args.mode), flush=True)
        rec = run_round(dev, r, i + 1, args.warmup, args.shift, args.serial, args.mode)
        print("RESULT " + json.dumps(rec, ensure_ascii=False), flush=True)
        res.append(rec)

    ok = sum(1 for x in res if x["triggered"])
    print("SUMMARY " + json.dumps(
        {"n": len(res), "triggered": ok, "mode": args.mode,
         "rate": round(ok / max(len(res), 1) * 100, 1),
         "where": sorted({x["where"] for x in res if x["where"]})},
        ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
