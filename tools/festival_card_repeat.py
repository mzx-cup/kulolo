#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""节日祝福卡（10054 / AITIPS_HOLIDAY_WISHES_V2）重复触发成功率测试工具。

把 docs/festival_card_repro.md 里验证过的「单卡隔离 + 13 点后触发 + 递增分钟」
三条手法固化成可重复运行的脚本。方法论摘要：

1. 单卡隔离：每轮只触发一张节日卡，且每轮开头 pm clear 掉
   com.transsion.atomicbrain（清 DayCountAbility count 0->1 的消耗态）
   + com.transsion.launcher3（清小部件上的残留卡）。
   pm clear 会删掉 /data/user_de/0/com.transsion.atomicbrain/files/cards/ 下的
   卡面素材，必须等 atomicbrain 自动重拉云端配置并下载完 8 张卡面才能触发。
   等待时间实测 93~390s，故默认就绪上限 600s。

2. 13 点后触发：防窥卡（规则 28774 / AITIPS_Anti_Peeping_notice）的 ability2
   时间窗硬编码为 08:00~12:00，午后根本不派发，新年卡不会再被它抢首曝光。

3. 递增分钟：atomiccore（com.transsion.atomiccore，pm clear 清不到）持久保存
   上一轮节日卡的 updateTime（serviceInfoListRaw）。若两轮落在同一分钟同一秒，
   新 intent 的 updateTime 可能比旧记录小几十毫秒，被
   "handleCreateOrUpdateIntent: filter by updateTime" 判定过期直接丢弃
   （日志特征：dispatchServices availableIntentInfoToDispatch=[]）。
   故每轮用严格不同的分钟，保证新 updateTime 一定更大。

判定口径（judge()）：
  cfgHit     intentservice 层命中期望 configId（HolidayWishIntent: intentMatch）
  applyFirst launcher 层 apply visible first 给到节日卡（拿到首曝光位）
  exposed    onCardExposed call Aitips_AITIPS_HOLIDAY_WISHES_V2 计数
  ok         = applyFirst and exposed  ← 以「用户真的看到卡片」为准
另外统计 ellaE / antiE / utfilt 三个干扰源，用于诊断失败原因。

用法：
  python tools/festival_card_repeat.py <ROUNDS> <START> [READY_DEADLINE] [ORDER] [HOUR] [SERIAL]
    ROUNDS         轮数
    START          起始轮号（影响递增分钟：minute = 10 + 轮号）
    READY_DEADLINE 每轮就绪等待上限秒数，默认 600
    ORDER          卡片顺序，默认 xinnian,zhongqiu,duanwu
    HOUR           触发小时，默认 13（必须 >12 才能绕开防窥卡）
    SERIAL         设备序列号，默认 1647125633004405

产物（默认落到 <repo>/.dsh-tmp/ 下，可用 --out 改）：
  festival_rep/r<N>/<card>.png   每轮截图
  seg_festival_rep_r<N>_<card>.txt 每轮 logcat 快照
  festival_rep_progress.log      逐轮进度
  festival_rep_results.json      汇总结果

示例：
  python tools/festival_card_repeat.py 3 1 600
  python tools/festival_card_repeat.py 2 4 600 duanwu,zhongqiu 14
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

ADB = os.environ.get("ADB_BIN") or r"C:\Program Files\ADB\adb.exe"
DEFAULT_SERIAL = "1647125633004405"
DEFAULT_ORDER = "xinnian,zhongqiu,duanwu"
DEFAULT_HOUR = 13
READY_CARDS = 8  # 云端 HOLIDAY 卡表 cardsCount=8

# 云端卡表 version=20261117103805 cardsCount=8 里的节日卡。
# 注意新年是 2027-01-01（不是 2026-01-01），端午是 2026-06-19。
DATES = {
    "xinnian":  ((2027, 1, 1),  "2095699105023135744", "新年快乐"),
    "duanwu":   ((2026, 6, 19), "2095699412054577152", "端午佳节"),
    "zhongqiu": ((2026, 9, 25), "2102578052067364864", "团圆佳节"),
    "guoqing":  ((2026, 10, 1), "2102589882282151936", "国庆节快乐"),
    "dongzhi":  ((2026, 12, 21), "2095699412218155008", "冬至日"),
    "shengdan": ((2026, 12, 25), "2095699412868272128", "圣诞节快乐"),
}

_log_path = None


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    if _log_path:
        with open(_log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


class FestivalRunner:
    def __init__(self, serial, outdir, adb=ADB):
        self.adb = adb
        self.serial = serial
        self.outdir = outdir
        os.makedirs(outdir, exist_ok=True)
        self.shots = os.path.join(outdir, "festival_rep")
        os.makedirs(self.shots, exist_ok=True)
        self._device_shot = "/sdcard/_festival_rep.png"

    # ---------- adb ----------
    def sh(self, *args, timeout=90):
        try:
            p = subprocess.run(
                [self.adb, "-s", self.serial] + list(args),
                capture_output=True, text=True,
                encoding="utf-8", errors="ignore", timeout=timeout,
            )
            return p.stdout or ""
        except Exception as e:
            log("  !! adb failed %s: %s" % (args[:3], e))
            return ""

    def shot(self, path):
        self.sh("shell", "screencap", "-p", self._device_shot)
        subprocess.run(
            [self.adb, "-s", self.serial, "pull", self._device_shot, path],
            capture_output=True,
        )
        return os.path.exists(path)

    # ---------- 设备准备 ----------
    def prepare(self):
        """设备基础设置。logcat -G 最关键：默认 256 KiB 环形缓冲会在
        pm clear 后的 100~400s 就绪等待里把下载日志冲掉，导致永远判不出就绪。"""
        self.sh("shell", "logcat", "-G", "16M")
        self.sh("shell", "svc", "power", "stayon", "true")
        self.sh("shell", "input", "keyevent", "224")
        self.sh("shell", "input", "keyevent", "82")

    def guard_gms(self):
        """禁掉 GMS 防止工厂重置。

        GMS 的 ZeroTouchTask 在 setup wizard 未完成 zero-touch 配置时会广播
        工厂重置；把日期拨到 2026 年早期会放大这个判定（实测已触发两次：
        log_v8_r10 与 v17 R4）。单组件禁用被 SecurityException 拒绝、adb root
        在 production build 上也不可用，只能整包 disable-user。
        卡链路（atomicbrain/atomiccore/launcher3）不依赖 GMS，禁用后无副作用。
        """
        out = self.sh("shell", "pm", "list", "packages", "-d", "|", "grep",
                      "com.google.android.gms")
        if "com.google.android.gms" not in out:
            r = self.sh("shell", "pm", "disable-user", "--user", "0",
                        "com.google.android.gms").strip()
            log("  GMS guard -> " + r)

    # ---------- 就绪判据 ----------
    def ready(self):
        """卡面下载完成数。

        判据只看 HOLIDAY_<id>_bg.png 的去重计数：atomicbrain 拉完云端配置后会
        给每张卡下载 bg.png（部分卡另有 effect.mp4）。必须用 sort -u 去重，
        同一文件名会重复打印。

        注意不能用 'getHolidayCardConfig onSuccess' 作为判据：adb 会把 shell
        命令回显进 logcat，而 ready() 的命令文本里就含这个字符串，会造成假阳性。
        """
        txt = self.sh("shell",
                      "logcat -d -v brief | grep -oE 'HOLIDAY_[0-9]+_bg' | sort -u",
                      timeout=45)
        return len(set(re.findall(r"HOLIDAY_(\d+)_bg", txt)))

    def wait_ready(self, deadline_s):
        t0 = time.time()
        deadline = t0 + deadline_s
        n = 0
        while time.time() < deadline:
            n = self.ready()
            if n >= READY_CARDS:
                break
            log("  ready? cards=%d elapsed=%ds" % (n, int(time.time() - t0)))
            # 保持屏幕亮着：熄屏时 atomicbrain 可能推迟下载
            self.sh("shell", "input", "keyevent", "224")
            time.sleep(6)
        return n, int(time.time() - t0)

    # ---------- 单轮 ----------
    def reset_state(self):
        """清 DayCount 消耗态 + launcher 残留卡。

        只清 atomicbrain 与 launcher3，刻意不清 atomiccore：
        清 atomiccore 会连带清掉 updateTime 记录，看似更干净，但 main.py 的
        通用重试链路正是清三包，反而破坏「递增分钟」这条规律的前提。
        这里保留 atomiccore 旧记录，靠每轮不同分钟让新记录一定更新。
        """
        r1 = self.sh("shell", "pm", "clear", "com.transsion.atomicbrain").strip()
        r2 = self.sh("shell", "pm", "clear", "com.transsion.launcher3").strip()
        log("  clear brain -> %s" % r1)
        log("  clear launch -> %s" % r2)

    def fire(self, epoch_ms):
        """拨时间 + 熄屏/亮屏/解锁，制造「当天首次解锁」事件。

        节日卡规则 10054 的条件是 ability1(unlock) AND ability22(day max count
        1)，所以熄屏再解锁是必需品；时间点本身只要落在 12:00 之后就避开防窥卡。
        """
        self.sh("shell", "cmd", "alarm", "set-time", str(epoch_ms))
        time.sleep(0.8)
        self.sh("shell", "input", "keyevent", "26")   # 熄屏
        time.sleep(1.2)
        self.sh("shell", "input", "keyevent", "224")  # 亮屏
        time.sleep(2.2)
        self.sh("shell", "input", "keyevent", "82")   # 解锁
        time.sleep(1.6)

    def dump_seg(self, path):
        txt = self.sh("shell", "logcat", "-d", "-v", "time", timeout=90)
        with open(path, "w", encoding="utf-8", errors="ignore") as f:
            f.write(txt)
        return len(txt.splitlines())

    # ---------- 判定 ----------
    def judge(self, segfile, card, cfg, rnd):
        seg = ""
        if os.path.exists(segfile):
            seg = open(segfile, encoding="utf-8", errors="ignore").read()
        cfg_hit = 1 if ("configId=" + cfg) in seg else 0
        apply_first = 1 if re.search(
            r"apply visible first cardId=\S*AITIPS_HOLIDAY_WISHES_V2", seg) else 0
        exposed = len(re.findall(
            r"onCardExposed call Aitips_AITIPS_HOLIDAY_WISHES_V2", seg))
        m = re.search(
            r"apply visible first cardId=\S*?(AITIPS_[A-Za-z_]+|RANDOM_[A-Za-z_]+|Skill_\w+)",
            seg)
        first_who = m.group(1) if m else "none"
        utd = re.search(r"filter by updateTime\. (\d+), (\d+), (-?\d+)", seg)
        update_filter = utd.group(0)[18:] if utd else "none"
        ella_exp = len(re.findall(r"onCardExposed call Aitips_Skill_Ella", seg))
        anti_exp = len(re.findall(
            r"onCardExposed call Aitips_AITIPS_Anti_Peeping_notice", seg))
        no_active = 1 if "no active holiday card" in seg else 0
        dispatched = len(re.findall(
            r"dispatchServices availableIntentInfoToDispatch=\[[^\]]*HOLIDAY", seg))
        row = dict(
            round=rnd, card=card, segLines=len(seg.splitlines()),
            cfgHit=cfg_hit, noActive=no_active, dispatched=dispatched,
            applyFirst=apply_first, exposed=exposed, firstWho=first_who,
            ellaExp=ella_exp, antiExp=anti_exp, updateFilter=update_filter,
            ok=bool(apply_first and exposed),
        )
        log("  [%s r%d] cfgHit=%d noAct=%d dispHOL=%d applyFirst=%d firstWho=%s "
            "exp=%d ellaE=%d antiE=%d utfilt=%s ok=%s"
            % (card, rnd, cfg_hit, no_active, dispatched, apply_first, first_who,
               exposed, ella_exp, anti_exp, update_filter, row["ok"]))
        return row

    def run(self, rounds, start, deadline_s, order, hour):
        log("### festival repeat start rounds=%d start=%d deadline=%ds order=%s hour=%d serial=%s"
            % (rounds, start, deadline_s, order, hour, self.serial))
        self.prepare()
        self.guard_gms()
        rows = []
        res_path = os.path.join(self.outdir, "festival_rep_results.json")

        for i, rnd in enumerate(range(start, start + rounds)):
            card = order[i % len(order)]
            if card not in DATES:
                log("  unknown card %s, skip" % card)
                continue
            (y, mo, d), cfg, title = DATES[card]
            # 递增分钟：保证新 updateTime 严格大于 atomiccore 里存的旧记录
            minute = (10 + rnd) % 60
            ms = epoch_ms(y, mo, d, hour, minute)
            log("=== R%d card=%s(%s) target=%04d-%02d-%02d %02d:%02d ==="
                % (rnd, card, title, y, mo, d, hour, minute))

            self.guard_gms()
            # 先回真实时间，云端配置才能拉下来（证书链校验依赖正确系统时间）
            self.sh("shell", "settings", "put", "global", "auto_time", "1")
            time.sleep(6)
            self.sh("shell", "logcat", "-c")
            time.sleep(0.8)

            self.reset_state()
            self.sh("shell", "input", "keyevent", "224")
            time.sleep(3)
            self.sh("shell", "input", "keyevent", "3")  # HOME
            time.sleep(1)

            n, waited = self.wait_ready(deadline_s)
            log("  READY cards=%d after %ds" % (n, waited))
            if n < READY_CARDS:
                log("  NOT READY, skip round")
                continue
            time.sleep(2)

            # 钉住时间后再触发，否则设备会跟真实时间漂走
            self.sh("shell", "settings", "put", "global", "auto_time", "0")
            time.sleep(2)
            rd = os.path.join(self.shots, "r%d" % rnd)
            os.makedirs(rd, exist_ok=True)
            self.sh("shell", "logcat", "-c")
            time.sleep(0.8)

            log("  fire %s at %s" % (card, time.strftime("%H:%M:%S")))
            self.fire(ms)
            self.shot(os.path.join(rd, card + ".png"))
            time.sleep(1.8)

            segfile = os.path.join(
                self.outdir, "seg_festival_rep_r%d_%s.txt" % (rnd, card))
            log("  seg lines=%d" % self.dump_seg(segfile))
            row = self.judge(segfile, card, cfg, rnd)
            row["readySec"] = waited
            rows.append(row)
            with open(res_path, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False, indent=1)

        total = len(rows)
        ok = sum(1 for r in rows if r["ok"])
        cfg_n = sum(1 for r in rows if r["cfgHit"])
        log("===== TOTAL displayOK %d/%d = %.1f%% ; cfgHit %d/%d = %.1f%% ====="
            % (ok, total, 100.0 * ok / max(total, 1),
               cfg_n, total, 100.0 * cfg_n / max(total, 1)))
        log("=== festival repeat DONE ===")
        return rows


def epoch_ms(y, m, d, hh, mm, ss=0, tz_hours=8):
    """按 +08:00 算 epoch 毫秒。设备时区是 China/Shanghai。"""
    return int(dt.datetime(y, m, d, hh, mm, ss,
                           tzinfo=dt.timezone(dt.timedelta(hours=tz_hours))
                           ).timestamp() * 1000)


def main():
    global _log_path
    ap = argparse.ArgumentParser(
        description="节日祝福卡重复触发成功率测试（详见 docs/festival_card_repro.md）")
    ap.add_argument("rounds", type=int, help="轮数")
    ap.add_argument("start", type=int, help="起始轮号")
    ap.add_argument("ready_deadline", type=int, nargs="?", default=600,
                    help="每轮就绪等待上限秒数，默认 600")
    ap.add_argument("order", nargs="?", default=DEFAULT_ORDER,
                    help="卡片顺序，默认 " + DEFAULT_ORDER)
    ap.add_argument("hour", type=int, nargs="?", default=DEFAULT_HOUR,
                    help="触发小时，默认 %d（须 >12 才绕开防窥卡）" % DEFAULT_HOUR)
    ap.add_argument("serial", nargs="?", default=DEFAULT_SERIAL,
                    help="设备序列号，默认 " + DEFAULT_SERIAL)
    ap.add_argument("--out", default=None, help="产物目录")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    outroot = args.out or os.path.join(os.path.dirname(here), ".dsh-tmp")
    os.makedirs(outroot, exist_ok=True)
    _log_path = os.path.join(outroot, "festival_rep_progress.log")

    if os.path.exists(_log_path):
        os.remove(_log_path)

    if args.hour <= 12:
        log("WARNING: hour=%d <= 12，防窥卡窗口(08:00~12:00)内，首曝光可能被抢"
            % args.hour)

    order = [c.strip() for c in args.order.split(",") if c.strip()]
    runner = FestivalRunner(args.serial, outroot)
    runner.run(args.rounds, args.start, args.ready_deadline, order, args.hour)


if __name__ == "__main__":
    main()
