r"""运行日志落盘：把后端的关键动作写进 %APPDATA%\phone-remote\logs\app-YYYYMMDD.log。

为什么需要
--------------------------------------------------
以前后端只在内存里攒事件（前端 `/api/events` 拉完就没了），HTTP 访问日志被
`log_message` 直接 pass 掉，异常只 `print` 到 stderr —— 而桌面宿主把 stderr 丢掉。
结果就是「用户说刚才那台手机失败了，但没有任何地方能看到刚才发生了什么」，
排查只能靠复现。这里把四类东西落到磁盘：

* 进程启停（版本、端口、是不是安装版、状态目录）
* 场景事件（和前端看到的那条事件流同源，截图的 base64 不落盘）
* HTTP 请求（只记非轮询的；`/api/status`、`/api/events` 每秒都在打，全记一天几十万行）
* 未捕获异常（含完整 traceback，线程里的也算）

约定
--------------------------------------------------
* **永远不抛异常**：日志写不进去（只读盘、权限、磁盘满）也不能影响主流程。
* 一行一条、UTF-8、文本里的换行压成 `\n`，方便 grep / 记事本直接看。
* 按天分文件；单文件超过 20 MB 轮转成 `.1`；只保留最近 14 天。
"""
from __future__ import annotations

import os
import threading
import time
import traceback
from pathlib import Path

import app.infra.runtime_paths as runtime_paths

MAX_BYTES = 20 * 1024 * 1024
KEEP_DAYS = 14
_PREFIX = "app-"

_lock = threading.Lock()
_handle = None
_handle_day = ""
_handle_path: Path | None = None

# 轮询接口：正常返回时不落盘（出错照记）
_POLL_PATHS = ("/api/status", "/api/events", "/api/health", "/api/update/status")


def dir() -> Path:
    """日志目录，保证存在。"""
    p = runtime_paths.state_dir() / "logs"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def _day(ts: float) -> str:
    return time.strftime("%Y%m%d", time.localtime(ts))


def _stamp(ts: float) -> str:
    t = time.localtime(ts)
    return time.strftime("%Y-%m-%d %H:%M:%S", t) + ".%03d" % int((ts % 1) * 1000)


def _flat(value) -> str:
    text = str(value).replace("\r", "\\r").replace("\n", "\\n")
    return text if len(text) <= 400 else text[:400] + "…"


def _prune(folder: Path, today: str) -> None:
    """删掉超过 KEEP_DAYS 的旧日志（按文件名里的日期判断）。"""
    try:
        cutoff = time.time() - KEEP_DAYS * 86400
    except Exception:  # noqa: BLE001
        return
    for p in folder.glob(_PREFIX + "*.log*"):
        name = p.name[len(_PREFIX):]
        digits = "".join(ch for ch in name[:8] if ch.isdigit())
        if len(digits) != 8:
            continue
        try:
            when = time.mktime(time.strptime(digits, "%Y%m%d"))
        except (ValueError, OverflowError):
            continue
        if when < cutoff:
            try:
                p.unlink()
            except OSError:
                pass


def _open(folder: Path, today: str):
    global _handle, _handle_day, _handle_path
    if _handle is not None and _handle_day == today:
        return _handle
    if _handle is not None:
        try:
            _handle.close()
        except OSError:
            pass
        _handle = None
    path = folder / f"{_PREFIX}{today}.log"
    try:
        if path.exists() and path.stat().st_size >= MAX_BYTES:
            os.replace(path, folder / f"{_PREFIX}{today}.log.1")
    except OSError:
        pass
    _handle = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    _handle_day = today
    _handle_path = path
    _prune(folder, today)
    return _handle


def _append(line: str) -> None:
    folder = dir()
    today = _day(time.time())
    fh = _open(folder, today)
    fh.write(line + "\n")
    try:
        fh.flush()
    except OSError:
        pass


def write(kind: str, msg: str = "", **fields) -> None:
    """写一行日志。kind 是分类（startup/evt/http/error/...），fields 追加成 k=v。"""
    try:
        now = time.time()
        parts = [_stamp(now), "[" + _flat(kind) + "]"]
        for key, value in fields.items():
            if value is None or value == "":
                continue
            parts.append("%s=%s" % (key, _flat(value)))
        if msg:
            parts.append(_flat(msg))
        line = " ".join(parts)
        with _lock:
            _append(line)
    except Exception:  # noqa: BLE001 —— 日志永远不能影响主流程
        pass


def info(msg: str, **fields) -> None:
    write("info", msg, **fields)


def warn(msg: str, **fields) -> None:
    write("warn", msg, **fields)


def error(msg: str, **fields) -> None:
    write("error", msg, **fields)


def event(e: dict) -> None:
    """场景事件（Session.emit 的同源副本）。截图的 base64 不落盘。"""
    try:
        if not isinstance(e, dict):
            return
        kind = str(e.get("t") or "event")
        fields = {}
        for key, value in e.items():
            if key in ("t", "png_b64"):
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                fields[key] = value
            else:
                fields[key] = repr(value)[:200]
        msg = ""
        if kind == "shot":
            msg = "截图 %d 字节(base64)" % len(str(e.get("png_b64") or ""))
        # 事件正文（例如 t=log 的 {"t": "log", "msg": "..."}）作为位置参数传给
        # write()；若仍留在 fields 里会与 write(kind, msg="", **fields) 的 msg
        # 形参冲突 → TypeError 被外层 except 吞掉 → evt:log 一条都落不了盘。
        if "msg" in fields:
            msg = str(fields.pop("msg") or "")
        write("evt:" + kind, msg, **fields)
    except Exception:  # noqa: BLE001
        pass


def exception(where: str, **fields) -> None:
    """记一条未捕获异常（带完整 traceback）。在 except 块里调用。"""
    try:
        write("error", where + " | " + traceback.format_exc().strip().replace("\n", " \\n "), **fields)
    except Exception:  # noqa: BLE001
        pass


def http(path: str, code: int = 0, size: int | str = "") -> None:
    """HTTP 访问日志：轮询接口只在出错时记。"""
    try:
        clean = str(path or "").split("?", 1)[0]
        if clean.startswith(_POLL_PATHS) and not (code >= 400):
            return
        write("http", "", path=_flat(path)[:160], code=code, size=size)
    except Exception:  # noqa: BLE001
        pass


def startup(**fields) -> None:
    write("startup", "后端启动", **fields)


def shutdown(reason: str = "") -> None:
    write("shutdown", "后端退出", reason=reason)


def install_thread_hook() -> None:
    """线程里没被接住的异常也落盘（默认只打到 stderr，桌面宿主会丢掉）。"""
    def hook(args) -> None:  # noqa: ANN001 —— threading.ExceptHookArgs
        try:
            where = "thread " + str(getattr(args.thread, "name", "?"))
            text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            write("error", where + " | " + text.strip().replace("\n", " \\n "))
        except Exception:  # noqa: BLE001
            pass

    try:
        threading.excepthook = hook
    except Exception:  # noqa: BLE001
        pass


def current_file() -> Path | None:
    """当前正在写的日志文件（给「日志在哪」这类提示用）。"""
    return _handle_path
