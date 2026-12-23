r"""Durable run statistics shared by every browser. Atomic writes, serialized merges.

Several backend instances can run at once (different ports) and they all share
one %APPDATA%\phone-remote state directory, so the merge has to be safe across
processes. A plain threading.Lock is not enough: two processes used to open the
same ``run_history.tmp`` and the loser failed with
``PermissionError: [Errno 13] Permission denied: ...run_history.tmp``
(the in-process lock does not stop the other process, and Windows refuses to
replace a file another process still holds open).

Fix: a real cross-process lock file plus a per-process temporary name.
"""
import contextlib
import json
import os
import re
import threading
import time
from app.infra.runtime_paths import state_path

_lock = threading.Lock()
_LOCK_TIMEOUT_SEC = 20.0
_REPLACE_RETRIES = 40
_DIAG_ID_RE = re.compile(r"^[0-9a-f]{16}$")


def _acquire(handle, deadline):
    """Take an exclusive OS-level lock on the first byte of ``handle``."""
    try:
        import msvcrt
    except ImportError:  # POSIX
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return lambda: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    while True:
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)
    return lambda: (handle.seek(0), msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1))


@contextlib.contextmanager
def _state_lock(path):
    """Cross-process critical section for one state file."""
    lock_path = path.with_suffix(".lock")
    handle = open(lock_path, "a+b")
    try:
        release = _acquire(handle, time.monotonic() + _LOCK_TIMEOUT_SEC)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                release()
    finally:
        handle.close()


def _atomic_write(path, rows):
    """Write ``rows`` to ``path`` atomically; never touches another process's temp."""
    # Per-process temp name: two backends merging at the same time must not share
    # one .tmp, otherwise one of them fails to open/replace the other's file.
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with temp.open("w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(_REPLACE_RETRIES):
            try:
                os.replace(temp, path)
                return
            except PermissionError:
                # A reader (or an indexer) may hold the target for a moment.
                if attempt == _REPLACE_RETRIES - 1:
                    raise
                time.sleep(0.05)
    finally:
        with contextlib.suppress(OSError):
            temp.unlink()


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
        clean = {k: row[k] for k in (*fields, "ok", "ts", "durationSec")}
        # Optional link to a generated diagnostics ZIP. Old rows stay readable;
        # malformed ids from clients are dropped rather than persisted.
        diag = row.get("diagnosticId")
        if isinstance(diag, str) and _DIAG_ID_RE.fullmatch(diag):
            clean["diagnosticId"] = diag
        valid.append(clean)
    with _lock:
        path = state_path("run_history.json")
        with _state_lock(path):
            saved = {r["key"]: r for r in _read()}
            for row in valid:
                saved.setdefault(row["key"], row)
            rows = sorted(saved.values(), key=lambda x: x["ts"])
            _atomic_write(path, rows)
            return rows


def record_run(serial, run, scenarios, *, diagnostic_id=None):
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
    elif result.get("path") == "sms" or sid in ("flight_reminder", "baggage_carousel"):
        method = "短信感知"
    started = run["started_at"]
    finished = run.get("finished_at") or started
    row = dict(key=f"{serial}:{started}", scenarioId=sid,
               title=scenario.get("title", sid), group=scenario.get("group") or scenario.get("tag") or "其他",
               method=method, serial=serial, ts=round(finished * 1000),
               durationSec=max(0, round(finished - started)),
               ok=not run.get("error") and result.get("confirmed_ok") is not False and result.get("ok") is not False)
    if isinstance(diagnostic_id, str) and _DIAG_ID_RE.fullmatch(diagnostic_id):
        row["diagnosticId"] = diagnostic_id
    merge([row])
