"""Durable run statistics shared by every browser. Atomic writes, serialized merges."""
import json
import os
import threading
from runtime_paths import state_path

_lock = threading.Lock()


def _read():
    path = state_path("run_history.json")
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def list_records():
    with _lock:
        return _read()


def merge(records):
    if not isinstance(records, list) or len(records) > 800:
        raise ValueError("records must be an array of at most 800 records")
    valid = []
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("invalid record")
        fields = ("key", "scenarioId", "title", "group", "method", "serial")
        if any(not isinstance(row.get(k), str) or len(row[k]) > 500 for k in fields):
            raise ValueError("invalid record text")
        if type(row.get("ok")) is not bool:
            raise ValueError("invalid result")
        import math
        if any(type(row.get(k)) not in (int, float) or not math.isfinite(row[k]) or row[k] < 0 for k in ("ts", "durationSec")):
            raise ValueError("invalid record time")
        valid.append({k: row[k] for k in (*fields, "ok", "ts", "durationSec")})
    with _lock:
        saved = {r["key"]: r for r in _read()}
        for row in valid:
            saved.setdefault(row["key"], row)
        rows = sorted(saved.values(), key=lambda x: x["ts"])
        path = state_path("run_history.json")
        temp = path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        return rows


def record_run(serial, run, scenarios):
    if run.get("running") or not run.get("started_at") or not (run.get("result") or run.get("error")):
        return
    sid = run.get("scenario") or "unknown"
    scenario = next((s for s in scenarios if s["id"] == sid), {})
    result = run.get("result") or {}
    text = str(scenario.get("desc", ""))
    method = "系统事件"
    for words, label in [(('直投', 'mock'), 'Mock 直投'), (('锁屏', '息屏'), '锁屏唤醒'), (('时间', '日期', '生日'), '时间触发'), (('位置', '跨国', '天气'), '位置感知'), (('电量', '断网', '停电'), '状态变化')]:
        if any(w in text for w in words):
            method = label
            break
    # 实际路径优先，不能因说明写了“不回退直投”就把短信运行统计成 Mock。
    if result.get("path") == "mock" or result.get("mode") == "mock":
        method = "Mock 直投"
    elif result.get("path") == "sms" or sid in ("flight_reminder", "flight_delay", "baggage_carousel"):
        method = "短信感知"
    started = run["started_at"]
    finished = run.get("finished_at") or started
    merge([dict(key=f"{serial}:{started}", scenarioId=sid,
                title=scenario.get("title", sid), group=scenario.get("group") or scenario.get("tag") or "其他",
                method=method, serial=serial, ts=round(finished * 1000),
                durationSec=max(0, round(finished - started)),
                ok=not run.get("error") and result.get("confirmed_ok") is not False and result.get("ok") is not False)])
