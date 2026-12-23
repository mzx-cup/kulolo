"""Per-run diagnostic bundles: sanitized JSONL events + metadata in a small ZIP.

Bundles live under ``state_dir()/diagnostics/<run-id>.zip`` and are written after
the runner has finished its cleanup. They intentionally exclude screenshots and
other binary payloads, hash device serials, and apply best-effort text redaction.
Free-form log messages may still contain product content: inspect before sharing.

This module is pure standard library plus ``runtime_paths`` so runner/server and
offline tests can use it without importing the HTTP or scenario layers.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import app.infra.runtime_paths as runtime_paths

SCHEMA = 1
REDACTION_SCHEMA = 1
KEEP_BUNDLES = 50
MAX_EVENTS = 2000
MAX_ITEMS = 80
MAX_DEPTH = 8
MAX_TEXT = 4000
_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_write_lock = threading.Lock()

# Binary fields are dropped entirely instead of retaining even a placeholder per pixel.
_BINARY_KEYS = {
    "png", "png_b64", "img", "img_b64", "image", "image_b64", "image_base64",
    "screenshot", "screenshot_b64", "screenshot_png", "apk_b64", "raw_bytes",
    "base64", "data_url",
}
_SERIAL_KEYS = {"serial", "serialno", "serial_number", "device_serial", "sn", "android_serial"}
_SENSITIVE_KEY_PARTS = (
    "password", "passwd", "passphrase", "secret", "token", "authorization",
    "cookie", "credential", "api_key", "apikey", "access_key", "private_key",
    "phone", "mobile", "telephone", "msisdn", "imei", "imsi", "iccid",
    "macaddress", "mac_address", "sms_body", "sms_text", "sms_content",
    "smscontent", "verification_code", "verificationcode", "otp",
    "address", "street", "latitude", "longitude", "coordinates", "email",
    "bank_card", "bankcard", "card_number", "id_number",
)
_SENSITIVE_KEYS = {"body", "text", "content", "phone", "mobile", "tel", "telephone", "lat", "lon", "location"}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]+")
_WIN_USER_RE = re.compile(r"(?i)([A-Z]:\\Users\\)[^\\\r\n\s]+")
_UNIX_USER_RE = re.compile(r"(/home/)[^/\s]+")
_KV_SECRET_RE = re.compile(r"(?i)(\b(?:token|password|passwd|secret|api[_-]?key|access_token|refresh_token|authorization)=)([^&\s\"\']+)")
_OTP_RE = re.compile(r"((?:验证码|校验码|动态码|verification code|security code|\botp\b)[：:\s=]*)([A-Za-z0-9-]{4,12})", re.I)
_MAC_RE = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")
_CN_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_INTL_PHONE_RE = re.compile(r"(?<![\w+])\+\d[\d\s()-]{7,}\d(?![\w])")
_LONG_DIGITS_RE = re.compile(r"(?<!\d)\d{8,}(?!\d)")
_OPAQUE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9-]{8,}(?![A-Za-z0-9-]))(?=[A-Za-z0-9-]*[A-Za-z])(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]+")
_IPV4_RE = re.compile(r"(?<![\d.])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![\d.])")


def diagnostics_dir() -> Path:
    """Directory for generated ZIPs; state_dir() honors PHONE_REMOTE_STATE."""
    return runtime_paths.state_dir() / "diagnostics"


def serial_fingerprint(serial: object) -> str:
    """Stable non-reversible correlation id; the raw serial is never stored."""
    raw = str(serial or "")
    return hashlib.sha256(("phone-remote:device:" + raw).encode("utf-8")).hexdigest()[:16]


def run_id_for(serial: object, started_at: object) -> str:
    raw = f"phone-remote:run:{serial}:{float(started_at):.6f}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def valid_bundle_id(bundle_id: object) -> bool:
    return isinstance(bundle_id, str) and _ID_RE.fullmatch(bundle_id) is not None


def _scrub_url(match: re.Match) -> str:
    raw = match.group(0).rstrip(".,;:!?)")
    suffix = match.group(0)[len(raw):]
    try:
        parts = urlsplit(raw)
        host = parts.hostname or ""
        netloc = f"{host}:{parts.port}" if parts.port else host
        clean = urlunsplit((parts.scheme, netloc, parts.path or "/", "", ""))
        if parts.query:
            clean += "?[redacted:query]"
        if parts.fragment:
            clean += "#[redacted:fragment]"
        return clean + suffix
    except ValueError:
        return "[redacted:url]" + suffix


def _scrub_ip(match: re.Match) -> str:
    return match.group(0) if match.group(0).startswith("127.") else "[redacted:ip]"


def sanitize_text(value: object, secrets: tuple[str, ...] | list[str] = ()) -> str:
    """Best-effort redaction for free-form strings (ids, phones, codes, paths)."""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    for secret in sorted({str(s) for s in secrets if s and len(str(s)) >= 3}, key=len, reverse=True):
        text = text.replace(secret, "[redacted:device]")
    text = _WIN_USER_RE.sub(r"\1[redacted]", text)
    text = _UNIX_USER_RE.sub(r"\1[redacted]", text)
    text = _EMAIL_RE.sub("[redacted:email]", text)
    text = _URL_RE.sub(_scrub_url, text)
    text = _KV_SECRET_RE.sub(r"\1[redacted]", text)
    text = _OTP_RE.sub(r"\1[redacted:code]", text)
    text = _MAC_RE.sub("[redacted:mac]", text)
    text = _CN_MOBILE_RE.sub("[redacted:phone]", text)
    text = _INTL_PHONE_RE.sub("[redacted:phone]", text)
    text = _LONG_DIGITS_RE.sub("[redacted:number]", text)
    text = _OPAQUE_TOKEN_RE.sub("[redacted:id]", text)
    text = _IPV4_RE.sub(_scrub_ip, text)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "…[truncated]"
    return text


def _sensitive_key(key: str) -> bool:
    norm = key.lower().replace("-", "_")
    if norm in _SENSITIVE_KEYS:
        return True
    return any(part in norm for part in _SENSITIVE_KEY_PARTS)


def sanitize(value, *, secrets: tuple[str, ...] | list[str] = (), _depth: int = 0, _seen=None):
    """Return a JSON-safe sanitized copy of *value* (bounded depth/length/list size)."""
    if _seen is None:
        _seen = set()
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"[omitted:binary {len(value)} bytes]"
    if isinstance(value, str):
        return sanitize_text(value, secrets)
    if _depth >= MAX_DEPTH:
        return "[truncated:depth]"
    oid = id(value)
    if oid in _seen:
        return "[omitted:cycle]"
    _seen.add(oid)
    try:
        if isinstance(value, dict):
            out = {}
            for raw_key, item in value.items():
                key = str(raw_key)
                norm = key.lower().replace("-", "_")
                if norm in _BINARY_KEYS:
                    continue
                if norm in _SERIAL_KEYS:
                    out[key] = f"fp:{serial_fingerprint(item)}" if item else ""
                elif _sensitive_key(key):
                    out[key] = "[redacted]"
                else:
                    out[key] = sanitize(item, secrets=secrets, _depth=_depth + 1, _seen=_seen)
            return out
        if isinstance(value, (list, tuple, set)):
            rows = list(value)
            out = [sanitize(x, secrets=secrets, _depth=_depth + 1, _seen=_seen) for x in rows[:MAX_ITEMS]]
            if len(rows) > MAX_ITEMS:
                out.append(f"[truncated:{len(rows) - MAX_ITEMS} items]")
            return out
        return sanitize_text(value, secrets)
    finally:
        _seen.discard(oid)


def _json_bytes(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n").encode("utf-8")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


_README = """手机遥控台 · 单次运行诊断包
================================

内容：manifest.json（信封/文件哈希/脱敏版本）、run.json（本次运行快照与参数）、
events.jsonl（按 id 排序的事件），异常时另有 error.txt（脱敏 traceback）。

已做的脱敏：
- 不包含截图、图片、APK、字节流和 base64 载荷，也不打包整个状态目录。
- 设备串号只保留不可逆指纹；手机号、验证码、邮箱、凭据、长数字/不透明标识、
  非回环 IP、URL 查询参数和用户目录名按规则替换。
- 结果与日志做深度、条数和长度截断；事件最多保留最近 %d 条。

边界：自由文本（如卡片文案、用户输入的事件名、错误消息）只能尽力脱敏，不能保证
清除所有姓名或语义隐私。对外发送前仍请人工检查；本包不含可恢复的设备原始信息。
再次运行或删除 diagnostics 目录不会影响历史统计和其他运行。
""" % MAX_EVENTS


def _outcome(run: dict) -> tuple[str, bool]:
    result = run.get("result") or {}
    if run.get("error"):
        return "failed", False
    ok = not (isinstance(result, dict) and (result.get("confirmed_ok") is False or result.get("ok") is False))
    return ("completed" if ok else "failed"), ok


def render_bundle(run: dict, *, scenario: dict | None = None, params: dict | None = None,
                  events: list | tuple = (), trace: str = "", serial: str = "",
                  app_version: str = "", created_at: float | None = None) -> tuple[str, bytes] | None:
    """Build ``(run-id, zip-bytes)`` or return None for an incomplete run."""
    if not isinstance(run, dict):
        return None
    try:
        started = float(run.get("started_at") or 0)
        finished = float(run.get("finished_at") or 0)
    except (TypeError, ValueError):
        return None
    if run.get("running") or started <= 0 or finished <= 0 or not (run.get("result") or run.get("error")):
        return None
    now = time.time() if created_at is None else float(created_at)
    bundle_id = run_id_for(serial, started)
    fingerprint = serial_fingerprint(serial)
    secrets = (str(serial or ""),)
    scenario = dict(scenario or {})
    sid = str(run.get("scenario") or scenario.get("id") or "unknown")
    outcome, ok = _outcome(run)
    all_events = [e for e in (events or []) if isinstance(e, dict)]
    kept_events = all_events[-MAX_EVENTS:]
    safe_events = [sanitize(e, secrets=secrets) for e in kept_events]
    safe_run = sanitize(run, secrets=secrets)
    safe_run["diagnosticId"] = bundle_id
    safe_run["params"] = sanitize(params or {}, secrets=secrets)
    safe_run["scenarioTitle"] = sanitize_text(scenario.get("title") or sid, secrets)
    safe_run["scenarioGroup"] = sanitize_text(scenario.get("group") or scenario.get("tag") or "", secrets)
    files: dict[str, bytes] = {
        "run.json": _json_bytes(safe_run),
        "events.jsonl": (("\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in safe_events) + "\n") if safe_events else "").encode("utf-8"),
        "README.txt": _README.encode("utf-8"),
    }
    if trace:
        files["error.txt"] = sanitize_text(trace, secrets).encode("utf-8")
    manifest = {
        "schema": SCHEMA,
        "kind": "phone-remote-run-diagnostics",
        "id": bundle_id,
        "createdAt": _iso(now),
        "appVersion": str(app_version or ""),
        "scenario": {"id": sanitize_text(sid, secrets), "title": sanitize_text(scenario.get("title") or sid, secrets), "group": sanitize_text(scenario.get("group") or scenario.get("tag") or "", secrets)},
        "outcome": {"status": outcome, "ok": ok},
        "run": {
            "startedAt": _iso(started),
            "finishedAt": _iso(finished),
            "durationSec": max(0.0, round(finished - started, 3)),
            "serialFingerprint": fingerprint,
        },
        "events": {"total": len(all_events), "included": len(safe_events), "omitted": len(all_events) - len(safe_events)},
        "redaction": {"schema": REDACTION_SCHEMA, "binaryPayloads": "omitted", "serial": "salted-sha256-fingerprint"},
        "files": [{"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in sorted(files.items())],
    }
    files["manifest.json"] = _json_bytes(manifest)
    # ZIP timestamps only support years >= 1980; keep early clock fixtures deterministic.
    zip_time = list(time.localtime(now)[:6])
    zip_time[0] = max(1980, zip_time[0])
    with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024) as buf:
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for name in ("manifest.json", "run.json", "events.jsonl", "error.txt", "README.txt"):
                if name in files:
                    info = zipfile.ZipInfo(name, date_time=tuple(zip_time))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    zf.writestr(info, files[name])
        buf.seek(0)
        return bundle_id, buf.read()


def _prune(folder: Path) -> None:
    rows = []
    for path in folder.glob("*.zip"):
        if valid_bundle_id(path.stem):
            try:
                rows.append((path.stat().st_mtime_ns, path.stem, path))
            except OSError:
                continue
    rows.sort(reverse=True)
    for _, _, path in rows[KEEP_BUNDLES:]:
        try:
            path.unlink()
        except OSError:
            pass


def save_run_bundle(run: dict, **kwargs) -> Path | None:
    """Write a run ZIP atomically, prune old own bundles, return its path."""
    rendered = render_bundle(run, **kwargs)
    if rendered is None:
        return None
    bundle_id, data = rendered
    folder = diagnostics_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{bundle_id}.zip"
    temp = folder / f".{bundle_id}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        temp.write_bytes(data)
        for attempt in range(8):
            try:
                os.replace(temp, target)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.05)
    finally:
        try:
            temp.unlink()
        except OSError:
            pass
    with _write_lock:
        _prune(folder)
    return target


def bundle_path(bundle_id: object) -> Path | None:
    if not valid_bundle_id(bundle_id):
        return None
    path = diagnostics_dir() / f"{bundle_id}.zip"
    return path if path.is_file() else None


def read_bundle(bundle_id: object) -> bytes | None:
    path = bundle_path(bundle_id)
    if path is None:
        return None
    return path.read_bytes()
