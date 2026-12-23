"""按语言串行重采卡片图，产出 `<sid>_<lang>.png`（中文 / 英文 / 阿拉伯语）。

用法
----
    python tools/collect_multilang.py alarm_early_prompt alarm_early_close
    python tools/collect_multilang.py one_tap_taxi --langs en
    python tools/collect_multilang.py alarm_early_prompt --langs zh en

为什么要单独一个脚本
--------------------
`card_gallery.record()` 把每个场景固定存成 `<scenario_id>.png`，重跑就覆盖，
天然只能留「最后一次跑出来的语言」。而前端 `cardArt.ts` 的 `LANG_ART` 要的是
同场景多张不同语言的图，所以这里跑完一种语言就把图另存一份成
`<scenario_id>_<lang>.png`，再跑下一种。

语言怎么切
----------
后端 `POST /api/scenario/<id>` 支持 `locale` 参数（main.py:1999）：
传 `zh-Hans-CN` / `en-US` / `ar-SA` 会先调 `locale_switch.ensure_locale()`
把系统语言切过去（含必要重启，最长 240 秒），再跑场景。
**不传 locale 就沿用手机当前语言**，所以这里每种语言都显式传。

频控类的卡（礼拜模式）
----------------------
礼拜模式卡（rule 10098）有三条硬频控：ability 15（总共 3 次）、ability 43
（30 天内最大 2 次）、ability 21（距上次展示 ≥ 7 天）。它们都由 atomicbrain
按设备时间自己统计，外部改不了。`pm clear com.transsion.atomicbrain` 名义上能清，
但实测清完引擎不重新拉规则、反而长时间一张都不出（连试 4 轮全失败），不可用。

稳定做法是 `--shift N`：每种语言开跑前把设备日期往后推 N 天。第一次给个大的
（≥ 31 天）跳出 30 天窗口，之后每次给 ≥ 8 天满足间隔要求。用法：

    python tools/collect_multilang.py worship_mode --langs en ar --shift 60
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8765"

# 语言代号 → (设备 locale, 中文名)。顺序与 cardArt.ts 的 LANG_ART 一致。
LANGS = {
    "zh": ("zh-Hans-CN", "中文"),
    "en": ("en-US", "英语"),
    "ar": ("ar-SA", "阿拉伯语"),
}

# 每个场景一套默认参数（照 main.py 场景定义里的默认值取）。
SCENARIOS = {
    "alarm_early_prompt": {"wait_sec": 60, "method": "real"},
    "alarm_early_close": {"wait_sec": 60, "method": "real"},
    # 起床闹钟延迟卡（时间管理第一张）：预热默认 0（跳过，LK7k 实测 3/3 出卡，
    # 每轮省 10 分钟）；warmup=10 是 QA 原配方（10/10），要更保守可改回 10。
    # 建 04:01 闹钟，周三 23:33 起先
    # **做一次息屏/亮屏/解锁转换**（规则按 [23:30,23:40) 窗口的 screen/screenLock
    # 感知记录判定，窗口内必须发生过真实屏幕转换，全程亮屏零转换恒 duration=0
    # 不出卡），再保持解锁亮屏活跃到 23:40:30（窗口末态必须 active）。
    # 同一天只下发一次（rule 20002 BusinessDayCount maxCount=1 当日频控），
    # 三语连采必须 --shift 7 顺延日期。
    "wake_alarm_delay": {"warmup_min": 0, "wait_sec": 450, "method": "real"},
    "one_tap_taxi": {"wait_sec": 10},
    # 礼拜模式卡有硬频控（ability 15 总 3 次 / 43 三十天 2 次 / 21 间隔 7 天），
    # 采三语图必然要连出 3 次卡。**不要用 reset_freq=1**——实测 `pm clear
    # com.transsion.atomicbrain` 后引擎不重新拉规则，连试 4 轮都出不了卡（只有
    # 极少数几次碰巧成功），不可靠。
    # 可靠做法是把设备日期往后推（脚本外面先跑 `python _shift_date.py 60`）：
    # 推得足够远，30 天窗口里就没有历史展示了，ability 21/43 自然满足；每采完
    # 一种语言再推 ≥8 天，既能满足间隔 7 天，又不会在 30 天内超过 2 次。
    "worship_mode": {"lead_min": 18, "off_sec": 6, "wait_sec": 10,
                     "reset_freq": 0},
    # 重要日 8 张卡：birthday/exam 用 offset_days=4（前3天策划案），
    # 其余用 hour=9:30（当天祝福/提醒）。wait_sec=60 是息屏时间。
    "birthday":           {"offset_days": 4, "hour": 9, "minute": 30, "wait_sec": 60},
    "greeting":           {"hour": 9, "minute": 30, "wait_sec": 60},
    "anniversary":        {"offset_days": 4, "hour": 9, "minute": 30, "wait_sec": 60},
    "anniversary_greeting": {"hour": 9, "minute": 30, "wait_sec": 60},
    "exam":               {"offset_days": 4, "hour": 9, "minute": 30, "wait_sec": 60},
    "exam_greeting":      {"hour": 9, "minute": 30, "wait_sec": 60},
    "show_day":           {"hour": 9, "minute": 30, "wait_sec": 60},
    "important_day":      {"hour": 9, "minute": 30, "wait_sec": 60},
}

# 单张最长等多久：切语言最多 240s + wake_alarm_delay 全程（22:00 预热 10 分钟
# + 23:33 转换 + 活跃保持 450s + 探测/确认）实测约 1115s ≈ 18.6 分钟 + 90s 确认
# 循环 + 清缓存重试一轮，给到 35 分钟。
RUN_TIMEOUT = 35 * 60
POLL_GAP = 3

CARDS_SRC = Path.home() / "AppData" / "Roaming" / "phone-remote" / "cards"
CARD_DST = Path(__file__).resolve().parent.parent / "web-src" / "public" / "cards"


def _get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.load(r)


def _post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _health_scenario() -> str:
    try:
        return str(_get("/api/health").get("scenario") or "")
    except Exception:
        return ""


def _shift_device_date(days: int) -> bool:
    """把设备日期往后推 days 天。

    礼拜模式卡（rule 10098）的频控是 ability 15（总共 3 次）、43（30 天 2 次）、
    21（距上次 ≥7 天），都是引擎自己按设备时间算的、外部改不了。`pm clear
    com.transsion.atomicbrain` 虽然能清，但实测清完引擎不重新拉规则、反而长时间
    不出卡，不可靠。

    唯一稳定的办法是把设备时间往后拨：一次拨得足够远（≥ 31 天）就跳出了 30 天
    窗口，ability 43 归零；之后每种语言再拨 ≥8 天，既满足 ability 21 的间隔，
    又不会在 30 天里攒到 2 次。

    这里直接连 adb 改设备时间（不走后端场景），用 `fast_clock.set_datetime`
    保证会触发 TIME_SET 广播——注意设成「同一分钟」不会产生广播、规则不会重评。
    """
    try:
        import datetime as _dt
        import sys as _sys
        from pathlib import Path as _Path

        # 直接跑本脚本时 sys.path[0] 是 tools/，项目根（fast_clock、phone_ctl 所在）
        # 不在里面，必须补上，否则 `import fast_clock` 报 ModuleNotFoundError。
        _root = str(_Path(__file__).resolve().parent.parent)
        if _root not in _sys.path:
            _sys.path.insert(0, _root)

        import app.devices.fast_clock as fast_clock
        from app.devices.phone_ctl import Device, KEY_HOME

        serial = str(_get("/api/status").get("serial") or "").strip()
        if not serial:
            print("（推日期失败：/api/status 里没有 serial）", flush=True)
            return False
        dev = Device(serial=serial)
        dev.shell("settings put global auto_time 0")
        raw = (dev.shell("date +%Y-%m-%d") or "").strip()
        base = _dt.date.fromisoformat(raw)
        target = base + _dt.timedelta(days=days)
        ok = bool(fast_clock.set_datetime(dev, target, 12, 0))
        dev.key(KEY_HOME)
        now = (dev.shell("date") or "").strip()
        print(f"（设备日期 {base} → {target}，现在 {now}）", flush=True)
        return ok
    except Exception as exc:  # noqa: BLE001
        print(f"（推日期失败：{exc}）", flush=True)
        return False


def wait_idle(timeout: float = 300.0) -> bool:
    """等上一次场景彻底收尾（health.scenario 变空）。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not _health_scenario():
            return True
        time.sleep(2)
    return False


def run_one(sid: str, lang: str, params: dict, *, dry: bool = False) -> dict:
    """跑一个场景的一种语言，成功后把图另存成 <sid>_<lang>.png。"""
    loc, loc_name = LANGS[lang]
    before = _get("/api/cards").get("cards", {}).get(sid, {}).get("ts", 0)
    body = dict(params)
    body["locale"] = loc
    if dry:
        return {"ok": True, "dry": True, "body": body}

    try:
        resp = _post(f"/api/scenario/{sid}", body)
    except Exception as exc:
        return {"ok": False, "reason": f"启动失败：{exc}"}
    if resp.get("error"):
        return {"ok": False, "reason": resp["error"]}

    t0 = time.time()
    answered_ask = False
    while time.time() - t0 < RUN_TIMEOUT:
        time.sleep(POLL_GAP)
        # 有的场景会 r.ask()（比如节日 OOBE 国家），这里统一自动应答放行
        try:
            ev = _get("/api/events?after=0")
            for e in ev.get("events", []):
                if e.get("t") == "ask" and not answered_ask:
                    _post("/api/scenario/ask", {"ok": True})
                    answered_ask = True
        except Exception:
            pass
        if not _health_scenario():
            entry = _get("/api/cards").get("cards", {}).get(sid)
            # 注意：闹钟类场景的卡片识别是「当前屏命中关键词」，跑完但没命中时
            # 后端不会写卡片库；此时 ts 不变，据此判失败。换语言重跑时日历机会
            # 可能已被上一种语言消耗掉（同一周日只有一次出卡机会），
            # 所以失败不代表参数错了，脚本只如实报告，成功一张算一张。
            if entry and entry.get("ts", 0) > before:
                src = CARDS_SRC / (entry.get("file") or f"{sid}.png")
                if not src.is_file():
                    return {"ok": False, "reason": f"卡片库文件不存在：{src}"}
                prefix = "important_" if sid in ("birthday", "greeting",
                    "anniversary", "anniversary_greeting", "exam",
                    "exam_greeting", "show_day", "important_day") else ""
                CARD_DST.mkdir(parents=True, exist_ok=True)
                dst = CARD_DST / f"{prefix}{sid}_{lang}.png"
                shutil.copyfile(src, dst)
                return {"ok": True, "lang": lang, "lang_name": loc_name,
                        "file": str(dst), "bytes": dst.stat().st_size,
                        "text": entry.get("text", ""),
                        "elapsed": round(time.time() - t0)}
            return {"ok": False, "reason": "场景跑完了但没采到卡片图",
                    "elapsed": round(time.time() - t0)}
    return {"ok": False, "reason": f"超过 {RUN_TIMEOUT}s 仍未结束",
            "elapsed": round(time.time() - t0)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*", default=None,
                    help=f"场景 id，可多个。默认全部：{', '.join(SCENARIOS)}")
    ap.add_argument("--langs", nargs="*", default=None,
                    choices=list(LANGS), help="只跑这些语言，默认 zh en ar")
    ap.add_argument("--dry", action="store_true", help="只打印将发什么请求")
    ap.add_argument("--shift", type=int, default=0,
                    help="每采一种语言前把设备日期往后推 N 天（礼拜模式卡的频控只能这么绕；"
                         "第一次建议给 60，之后每次 ≥8）")
    args = ap.parse_args()

    sids = args.ids or list(SCENARIOS)
    langs = args.langs or list(LANGS)
    for sid in sids:
        if sid not in SCENARIOS:
            print(f"不认识的场景：{sid}（可选：{', '.join(SCENARIOS)}）")
            return 1

    total = len(sids) * len(langs)
    print(f"准备串行重采 {len(sids)} 个场景 × {len(langs)} 种语言 = {total} 张")
    print(f"语言：{'、'.join(LANGS[x][1] for x in langs)}")
    print(f"输出：{CARD_DST}")
    print("=" * 72)

    ok, fail = [], []
    n = 0
    for sid in sids:
        for lang in langs:
            n += 1
            _loc, loc_name = LANGS[lang]
            print(f"[{n}/{total}] {sid} · {loc_name} ... ", end="", flush=True)
            if not wait_idle():
                print("SKIP  上一个场景 5 分钟还没收尾")
                fail.append((sid, lang, "上一个场景没收尾"))
                continue
            if args.shift:
                _shift_device_date(args.shift)
            res = run_one(sid, lang, SCENARIOS[sid], dry=args.dry)
            if res["ok"]:
                if args.dry:
                    print(f"DRY  body={res['body']}")
                else:
                    ok.append((sid, lang))
                    print(f"OK  {res['bytes']} bytes  {res['text'][:26]}  "
                          f"({res['elapsed']}s)")
            else:
                fail.append((sid, lang, res.get("reason", "?")))
                print(f"FAIL  {res.get('reason','?')}")

    print("=" * 72)
    print(f"成功 {len(ok)} / {total}")
    if fail:
        print("失败：")
        for sid, lang, why in fail:
            print(f"  - {sid} [{lang}]：{why}")
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
