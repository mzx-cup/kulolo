#!/usr/bin/env python3
"""Seed fixture events for important-day scenarios.

After the calendar DB was wiped (factory reset), all fixture events are gone.
This script triggers each important-day scenario once to create fixture events
via the calendar UI, then verifies they were registered in fixtures.json.

Usage:
    python tools/seed_fixtures.py                       # seed all missing
    python tools/seed_fixtures.py --only <ev_value>     # seed one
    python tools/seed_fixtures.py --check               # health check only
    python tools/seed_fixtures.py --fix                 # re-seed stale fixtures
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8765"
PARAMS = {"hour": 9, "minute": 30, "wait_sec": 60}
RUN_TIMEOUT = 10 * 60  # 10 minutes per scenario

FIXTURES_FILE = Path.home() / "AppData/Roaming/phone-remote/fixtures.json"

# ev_value -> (scenario_id, Chinese name)
SEED_SCENARIOS = [
    ("birthday", "birthday", "生日前3天策划案"),
    ("exam", "exam", "考试前3天"),
    ("performance", "show_day", "观演日当天"),
    ("none", "important_day", "重要日当天"),
    ("anniversary", "anniversary", "纪念日前3天"),
]


def _get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())


def _post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _device_id() -> str:
    """Get current device serial from the API."""
    try:
        status = _get("/api/status")
        return status.get("serial", "")
    except Exception:
        return ""


def load_fixtures(dev_id: str = "") -> dict:
    """Load fixtures for the given device (or current device if not specified)."""
    if not FIXTURES_FILE.exists():
        return {}
    data = json.loads(FIXTURES_FILE.read_text(encoding="utf-8-sig"))
    if not dev_id:
        dev_id = _device_id()
    return data.get("devices", {}).get(dev_id, {})


def run_one(ev_value: str, sid: str, name: str) -> dict:
    print(f"\n{'='*60}")
    print(f"Seeding [{ev_value}] via scenario '{sid}' ({name})")
    print(f"{'='*60}")

    # Check if fixture already exists
    dev_id = _device_id()
    fixtures = load_fixtures(dev_id)
    existing = fixtures.get(ev_value)
    if existing and existing.get("event_id"):
        print(f"  SKIP: fixture already exists, event_id={existing['event_id']}")
        return {"ok": True, "reason": "already_exists", **existing}

    # Trigger scenario
    try:
        resp = _post(f"/api/scenario/{sid}", PARAMS)
        print(f"  Triggered: {resp}")
    except Exception as e:
        print(f"  FAIL: trigger error: {e}")
        return {"ok": False, "reason": f"trigger_error: {e}"}

    # Poll for completion, auto-answer ask events
    t0 = time.time()
    answered_ask = False
    while time.time() - t0 < RUN_TIMEOUT:
        time.sleep(15)

        # Auto-answer ask events
        try:
            ev = _get("/api/events?after=0")
            for e in ev.get("events", []):
                if e.get("t") == "ask" and not answered_ask:
                    print(f"  Auto-answering ask: {e.get('msg', '')[:80]}")
                    _post("/api/scenario/ask", {"ok": True})
                    answered_ask = True
        except Exception:
            pass

        # Check status
        try:
            status = _get("/api/status")
            run = status.get("run", {})
            running = run.get("running", False)
            if not running:
                result = run.get("result", {})
                elapsed = int(time.time() - t0)
                print(f"  Finished after {elapsed}s: {json.dumps(result, ensure_ascii=False)[:200]}")

                # Verify fixture was registered
                fixtures = load_fixtures(dev_id)
                fx = fixtures.get(ev_value)
                if fx and fx.get("event_id"):
                    print(f"  OK: fixture registered, event_id={fx['event_id']}, title={fx.get('title')}")
                    return {"ok": True, "reason": "seeded", **fx}
                else:
                    print(f"  FAIL: scenario finished but fixture not registered for ev_value={ev_value}")
                    return {"ok": False, "reason": "fixture_not_registered"}
        except Exception as e:
            print(f"  Poll error: {e}")

    print(f"  FAIL: timeout after {RUN_TIMEOUT}s")
    try:
        _post("/api/scenario/stop", {})
    except Exception:
        pass
    return {"ok": False, "reason": f"timeout_{RUN_TIMEOUT}s"}


def main() -> int:
    mode_check = "--check" in sys.argv
    mode_fix = "--fix" in sys.argv
    only = None
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        if idx + 1 < len(sys.argv):
            only = sys.argv[idx + 1]

    if mode_check:
        return do_check()
    if mode_fix:
        return do_fix(only)

    results = {}
    for ev_value, sid, name in SEED_SCENARIOS:
        if only and ev_value != only:
            continue
        results[ev_value] = run_one(ev_value, sid, name)

    print(f"\n{'='*60}")
    print("SEED SUMMARY")
    print(f"{'='*60}")
    ok_count = 0
    for ev_value, r in results.items():
        status = "OK" if r.get("ok") else "FAIL"
        reason = r.get("reason", "")
        eid = r.get("event_id", "-")
        title = r.get("title", "-")
        print(f"  [{status}] {ev_value}: reason={reason}, event_id={eid}, title={title}")
        if r.get("ok"):
            ok_count += 1

    print(f"\n{ok_count}/{len(results)} seeded successfully")
    return 0 if ok_count == len(results) else 1


def _adb_query(where: str) -> list[dict]:
    """Query CalendarProvider events via adb."""
    try:
        out = subprocess.check_output(
            ["adb", "shell",
             f"content query --uri content://com.android.calendar/events"
             f" --projection _id:title"
             f" --where '{where}'"],
            timeout=15, text=True, stderr=subprocess.DEVNULL,
        )
    except Exception:
        return []
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("Row:"):
            continue
        row = {}
        for part in line.split(", ", 1)[-1].split(", "):
            if "=" in part:
                k, v = part.split("=", 1)
                row[k.strip()] = v.strip()
        rows.append(row)
    return rows


def _check_one(ev_value: str, fx: dict) -> str:
    """Return 'healthy', 'missing', or 'type_lost' for one fixture."""
    eid = fx.get("event_id")
    if not eid:
        return "missing"
    rows = _adb_query(f"_id={eid}")
    if not rows:
        return "missing"
    # For non-none types, verify extendedproperties type marker
    if ev_value != "none":
        try:
            out = subprocess.check_output(
                ["adb", "shell",
                 f"content query --uri content://com.android.calendar/extendedproperties"
                 f" --projection event_id:name:value"
                 f" --where 'event_id={eid}'"],
                timeout=15, text=True, stderr=subprocess.DEVNULL,
            )
            if f"value={ev_value}" not in out:
                return "type_lost"
        except Exception:
            return "type_lost"
    return "healthy"


def do_check() -> int:
    """Health check: report status of all registered fixtures."""
    dev_id = _device_id()
    fixtures = load_fixtures(dev_id)
    if not fixtures:
        print("No fixtures registered. Run seed first.")
        return 1

    print(f"\n{'='*60}")
    print(f"FIXTURE HEALTH CHECK (device: {dev_id})")
    print(f"{'='*60}")
    stale = []
    for ev_value, _, name in SEED_SCENARIOS:
        fx = fixtures.get(ev_value)
        if not fx:
            print(f"  [UNREG] {ev_value:15s} ({name})  — 未注册")
            stale.append(ev_value)
            continue
        status = _check_one(ev_value, fx)
        tag = {"healthy": "OK  ", "missing": "GONE", "type_lost": "TYPE"}.get(status, "????")
        eid = fx.get("event_id", "-")
        title = fx.get("title", "-")
        print(f"  [{tag}] {ev_value:15s} ({name})  event_id={eid}, title={title}")
        if status != "healthy":
            stale.append(ev_value)

    if stale:
        print(f"\n  [WARN] {len(stale)} stale fixture(s): {', '.join(stale)}")
        print(f"  Run with --fix to re-seed them.")
        return 1
    print(f"\n  [OK] All {len(fixtures)} fixtures healthy.")
    return 0


def do_fix(only: str | None = None) -> int:
    """Re-seed stale fixtures (missing or type_lost)."""
    dev_id = _device_id()
    fixtures = load_fixtures(dev_id)

    print(f"\n{'='*60}")
    print(f"AUTO RE-SEED (device: {dev_id})")
    print(f"{'='*60}")

    # Find stale fixtures
    to_fix = []
    for ev_value, sid, name in SEED_SCENARIOS:
        if only and ev_value != only:
            continue
        fx = fixtures.get(ev_value)
        if not fx:
            to_fix.append((ev_value, sid, name, "unregistered"))
            continue
        status = _check_one(ev_value, fx)
        if status != "healthy":
            to_fix.append((ev_value, sid, name, status))

    if not to_fix:
        print("  [OK] All fixtures healthy, nothing to fix.")
        return 0

    print(f"  Found {len(to_fix)} stale fixture(s) to re-seed:")
    for ev_value, _, name, reason in to_fix:
        print(f"    - {ev_value} ({name}): {reason}")

    results = {}
    for ev_value, sid, name, reason in to_fix:
        print(f"\n  Re-seeding {ev_value} ({reason})...")
        # Clear stale fixture first
        try:
            data = json.loads(FIXTURES_FILE.read_text(encoding="utf-8-sig"))
            dev_fixtures = data.get("devices", {}).get(dev_id, {})
            dev_fixtures.pop(ev_value, None)
            FIXTURES_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8")
        except Exception:
            pass
        results[ev_value] = run_one(ev_value, sid, name)

    print(f"\n{'='*60}")
    print("RE-SEED SUMMARY")
    print(f"{'='*60}")
    ok = sum(1 for r in results.values() if r.get("ok"))
    for ev_value, r in results.items():
        tag = "OK" if r.get("ok") else "FAIL"
        print(f"  [{tag}] {ev_value}: {r.get('reason', '')}")
    print(f"\n  {ok}/{len(results)} re-seeded")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
