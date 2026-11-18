#!/usr/bin/env python3
"""遍历重要日卡片场景，验证每个场景能否正常出卡。
用法:
    python -u tools/traverse_important_days.py              # 全部 8 个
    python -u tools/traverse_important_days.py --only birthday greeting  # 只跑指定
"""
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8765"
PARAMS = {"hour": 9, "minute": 30, "wait_sec": 60}
RUN_TIMEOUT = 10 * 60

# (scenario_id, 中文名, ev_value)
ALL_SCENARIOS = [
    ("birthday",              "生日前3天策划案", "birthday"),
    ("greeting",              "生日当天",        "birthday"),
    ("anniversary",           "纪念日前3天",      "anniversary"),
    ("anniversary_greeting",  "纪念日当天",       "anniversary"),
    ("exam",                  "考试前3天",        "exam"),
    ("exam_greeting",         "考试当天",         "exam"),
    ("show_day",              "观演日当天",       "performance"),
    ("important_day",         "重要日当天",       "none"),
]


def _get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())


def _post(path, body):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def run_one(sid, name, ev_value):
    print(f"\n{'='*50}")
    print(f"[{sid}] {name} (ev={ev_value})")
    print(f"{'='*50}")
    try:
        resp = _post(f"/api/scenario/{sid}", PARAMS)
        print(f"  Triggered: {resp}")
    except Exception as e:
        print(f"  FAIL: trigger error: {e}")
        return {"ok": False, "reason": f"trigger_error: {e}"}

    answered_ask = False
    t0 = time.time()
    while time.time() - t0 < RUN_TIMEOUT:
        time.sleep(10)
        # auto-answer any ask prompts
        try:
            ev = _get("/api/events?after=0")
            for e in ev.get("events", []):
                if e.get("t") == "ask" and not answered_ask:
                    _post("/api/scenario/ask", {"ok": True})
                    answered_ask = True
        except Exception:
            pass
        try:
            st = _get("/api/status")
        except Exception:
            continue
        run = st.get("run") or {}
        if not run.get("running"):
            result = run.get("result") or {}
            ok = result.get("ok", False)
            summary = result.get("summary", "")
            fid = result.get("fixture_event_id", "-")
            created = result.get("fixture_created", None)
            elapsed = int(time.time() - t0)
            tag = "OK" if ok else "FAIL"
            print(f"  {tag} after {elapsed}s: {summary}")
            print(f"       fixture_event_id={fid}, created={created}")
            return {"ok": ok, "reason": summary, "event_id": fid, "created": created, "elapsed": elapsed}
        # still running
        print(f"  ... running ({int(time.time()-t0)}s)", flush=True)

    print(f"  TIMEOUT after {RUN_TIMEOUT}s")
    return {"ok": False, "reason": "timeout"}


def main():
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    # handle --only flag
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        only = sys.argv[idx+1:]
    scenarios = [(s, n, e) for s, n, e in ALL_SCENARIOS if not only or s in only]
    print(f"Will run {len(scenarios)} scenario(s)")

    results = {}
    for sid, name, ev_value in scenarios:
        results[sid] = run_one(sid, name, ev_value)

    print(f"\n{'='*50}")
    print("TRAVERSAL SUMMARY")
    print(f"{'='*50}")
    ok_count = sum(1 for r in results.values() if r.get("ok"))
    for sid, name, ev_value in ALL_SCENARIOS:
        if sid not in results:
            continue
        r = results[sid]
        tag = "OK  " if r.get("ok") else "FAIL"
        reason = r.get("reason", "")[:60]
        elapsed = r.get("elapsed", "-")
        print(f"  [{tag}] {sid:25s} ({elapsed}s)  {reason}")
    print(f"\n  {ok_count}/{len(results)} scenarios succeeded")
    return 0 if ok_count == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
