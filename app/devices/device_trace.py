"""设备交互的可录制、可脱敏、可离线回放的高层代理。

定位：
- RecordingDevice 包在真实 Device 外，记录场景调用到的高层方法、参数、返回值、异常。
- ReplayDevice 不创建 adb 会话，严格按录制的调用顺序回放，默认还核对每次参数；
  多调用、少调用、改参数或方法顺序就会显式失败，避免“碰巧跑过”的假通过。
- VirtualClock 接管 time.time / time.sleep / time.monotonic，让等待类场景离线快进。

边界：
- 只覆盖通过代理对象走的高层调用。绕过 Device 直接 subprocess adb、访问 dev.d 或
  调用私有属性不在录制范围内；ReplayDevice.d 会明确报错，不静默放行。
- 录制文件可能含短信/设备串号等敏感数据。RecordingDevice(redact={"原文": "<占位>"})
  会对参数、返回值和元数据做字面量替换；二进制结果按 base64 保存，不参与文本替换，
  纳入版本库前仍须人工审阅。
"""
from __future__ import annotations

import base64
import importlib
import json
import math
import os
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping
from unittest.mock import patch

from app.devices.phone_ctl import Node

TRACE_VERSION = 1


class TraceError(RuntimeError):
    """录制/回放相关错误的基类。"""


class TraceFormatError(TraceError):
    """trace 文件结构或版本不受支持。"""


class TraceEncodeError(TraceError):
    """录制返回值不是可无损保存的数据类型。"""


class TraceReplayError(TraceError):
    """回放与录制不一致。"""


class TraceMismatch(TraceReplayError):
    """方法名、顺序或参数与录制不一致。"""


class TraceExhausted(TraceReplayError):
    """场景尝试越过录制末尾继续调用设备。"""


def _encode(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TraceEncodeError(f"无法保存非有限浮点数 {value!r}")
        return value
    if isinstance(value, Node):
        return {"$node": _encode(value.attrs)}
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, tuple):
        return {"$tuple": [_encode(v) for v in value]}
    if isinstance(value, list):
        return [_encode(v) for v in value]
    if isinstance(value, dict):
        if not all(type(k) is str for k in value):
            raise TraceEncodeError("字典键必须全部是字符串")
        return {k: _encode(v) for k, v in value.items()}
    raise TraceEncodeError(f"无法录制类型 {type(value).__module__}.{type(value).__name__} 的值")


def _decode(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, list):
        return [_decode(v) for v in value]
    if isinstance(value, dict):
        if len(value) == 1:
            if "$node" in value:
                attrs = _decode(value["$node"])
                if not isinstance(attrs, dict):
                    raise TraceFormatError("$node 必须是属性字典")
                return Node(attrs)
            if "$bytes" in value:
                raw = value["$bytes"]
                if not isinstance(raw, str):
                    raise TraceFormatError("$bytes 必须是 base64 字符串")
                try:
                    return base64.b64decode(raw.encode("ascii"), validate=True)
                except Exception as exc:
                    raise TraceFormatError(f"$bytes 不是合法 base64: {exc}") from exc
            if "$tuple" in value:
                raw = value["$tuple"]
                if not isinstance(raw, list):
                    raise TraceFormatError("$tuple 必须是数组")
                return tuple(_decode(v) for v in raw)
        return {k: _decode(v) for k, v in value.items()}
    raise TraceFormatError(f"trace 中出现未知 JSON 值类型: {type(value).__name__}")


def _encode_exception(exc: BaseException) -> dict[str, str]:
    cls = type(exc)
    return {"module": cls.__module__, "name": cls.__qualname__, "message": str(exc)}


_ALLOWED_ERROR_MODULES = ("builtins", "app.devices.phone_ctl")


def _decode_exception(data: Any) -> BaseException:
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("module", "name", "message")):
        raise TraceFormatError("error 必须是 {module,name,message} 字符串对象")
    module, name, message = data["module"], data["name"], data["message"]
    if module not in _ALLOWED_ERROR_MODULES or "<locals>" in name:
        return TraceReplayError(f"录制的异常 {module}.{name}: {message}")
    try:
        mod = importlib.import_module(module)
        cls = getattr(mod, name)
        if not (isinstance(cls, type) and issubclass(cls, BaseException)):
            raise TypeError("not an exception class")
        return cls(message)
    except Exception as exc:
        raise TraceFormatError(f"无法重建录制的异常 {module}.{name}: {exc}") from exc


def _redact_obj(value: Any, pairs: tuple[tuple[str, str], ...]) -> Any:
    if not pairs:
        return value
    if isinstance(value, str):
        for old, new in pairs:
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_redact_obj(v, pairs) for v in value]
    if isinstance(value, tuple):
        return tuple(_redact_obj(v, pairs) for v in value)
    if isinstance(value, dict):
        return {k: _redact_obj(v, pairs) for k, v in value.items()}
    return value


def _redaction_pairs(redact: Mapping[str, str] | None) -> tuple[tuple[str, str], ...]:
    if not redact:
        return ()
    pairs: list[tuple[str, str]] = []
    for old, new in redact.items():
        if not isinstance(old, str) or not old:
            raise ValueError("redact 的键必须是非空字符串")
        if not isinstance(new, str):
            raise ValueError("redact 的值必须是字符串")
        pairs.append((old, new))
    return tuple(pairs)


class RecordingDevice:
    """透明代理真实 Device；属性赋值（如 dev.log=r.log）转给被代理对象。"""

    def __init__(self, inner: Any, *, redact: Mapping[str, str] | None = None) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_calls", [])
        object.__setattr__(self, "_redact", _redaction_pairs(redact))

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        inner = object.__getattribute__(self, "_inner")
        attr = getattr(inner, name)
        if name == "log" or not callable(attr):
            return attr

        def invoke(*args: Any, **kwargs: Any) -> Any:
            try:
                encoded_args = _encode(args)
                encoded_kwargs = _encode(kwargs)
            except TraceEncodeError as exc:
                raise TraceEncodeError(f"录制 {name} 的参数失败: {exc}") from exc
            event: dict[str, Any] = {"method": name, "args": encoded_args, "kwargs": encoded_kwargs}
            pairs = object.__getattribute__(self, "_redact")
            calls = object.__getattribute__(self, "_calls")
            try:
                result = attr(*args, **kwargs)
            except BaseException as exc:
                event["error"] = _encode_exception(exc)
                calls.append(_redact_obj(event, pairs))
                raise
            try:
                event["result"] = _encode(result)
            except TraceEncodeError as exc:
                raise TraceEncodeError(f"录制 {name} 的返回值失败: {exc}") from exc
            calls.append(_redact_obj(event, pairs))
            return result

        invoke.__name__ = name
        return invoke

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            setattr(object.__getattribute__(self, "_inner"), name, value)

    @property
    def recorded_calls(self) -> list[dict[str, Any]]:
        return json.loads(json.dumps(object.__getattribute__(self, "_calls"), ensure_ascii=False))

    def to_trace(self, metadata: Mapping[str, Any] | None = None) -> dict[str, Any]:
        try:
            meta = _encode(dict(metadata or {}))
        except TraceEncodeError as exc:
            raise TraceEncodeError(f"录制元数据失败: {exc}") from exc
        pairs = object.__getattribute__(self, "_redact")
        return {
            "version": TRACE_VERSION,
            "metadata": _redact_obj(meta, pairs),
            "calls": self.recorded_calls,
        }

    def save(self, path: str | os.PathLike[str], metadata: Mapping[str, Any] | None = None) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.to_trace(metadata), ensure_ascii=False, indent=2) + "\n"
        fd, tmp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return target


def load_trace(path: str | os.PathLike[str]) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TraceFormatError(f"无法读取 trace {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != TRACE_VERSION:
        raise TraceFormatError(f"不支持的 trace 版本: {data.get('version') if isinstance(data, dict) else type(data).__name__}")
    if not isinstance(data.get("metadata"), dict) or not isinstance(data.get("calls"), list):
        raise TraceFormatError("trace 必须含 metadata 对象与 calls 数组")
    return data


class ReplayDevice:
    """按 trace 回放高层 Device 调用；不连接设备。"""

    def __init__(self, trace: Mapping[str, Any], *, strict_args: bool = True) -> None:
        if not isinstance(trace, Mapping) or trace.get("version") != TRACE_VERSION:
            raise TraceFormatError("不支持的 trace 版本")
        calls = trace.get("calls")
        metadata = trace.get("metadata", {})
        if not isinstance(calls, list) or not isinstance(metadata, dict):
            raise TraceFormatError("trace 必须含 metadata 对象与 calls 数组")
        parsed: list[tuple[str, Any, Any, BaseException | None, Any]] = []
        for i, event in enumerate(calls):
            if not isinstance(event, dict) or not isinstance(event.get("method"), str):
                raise TraceFormatError(f"calls[{i}] 缺少 method")
            if "args" not in event or "kwargs" not in event:
                raise TraceFormatError(f"calls[{i}] 缺少 args/kwargs")
            args = _decode(event["args"])
            kwargs = _decode(event["kwargs"])
            if not isinstance(args, (list, tuple)) or not isinstance(kwargs, dict):
                raise TraceFormatError(f"calls[{i}] 的 args 必须是数组、kwargs 必须是对象")
            args = tuple(args)
            has_error, has_result = "error" in event, "result" in event
            if has_error == has_result:
                raise TraceFormatError(f"calls[{i}] 必须且只能包含 error 或 result")
            error = _decode_exception(event["error"]) if has_error else None
            result = _decode(event["result"]) if has_result else None
            parsed.append((event["method"], args, kwargs, error, result))
        self._calls = parsed
        self._index = 0
        self._strict_args = bool(strict_args)
        self.metadata = dict(metadata)
        self.serial = metadata.get("serial", "") if isinstance(metadata.get("serial"), str) else ""
        self.log: Callable[..., None] = lambda *_a, **_k: None
        self.control: dict[str, Any] = {}

    @property
    def position(self) -> int:
        return self._index

    @property
    def remaining(self) -> int:
        return len(self._calls) - self._index

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if name == "d":
            raise TraceReplayError("录制只覆盖高层 Device 调用，禁止回放访问 dev.d（请改为高层方法）")

        def replay_method(*args: Any, **kwargs: Any) -> Any:
            return self._invoke(name, args, kwargs)

        replay_method.__name__ = name
        return replay_method

    def _invoke(self, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        pos = self._index
        if pos >= len(self._calls):
            raise TraceExhausted(f"trace 已耗尽（共 {len(self._calls)} 次调用），场景仍调用 {name}(*{args!r}, **{kwargs!r})")
        method, exp_args, exp_kwargs, error, result = self._calls[pos]
        if method != name:
            raise TraceMismatch(f"第 {pos + 1} 次调用不一致：录制为 {method}，回放为 {name}")
        if self._strict_args and (list(exp_args) != list(args) or exp_kwargs != kwargs):
            raise TraceMismatch(f"第 {pos + 1} 次调用 {name} 参数不一致：录制 args={exp_args!r} kwargs={exp_kwargs!r}，回放 args={args!r} kwargs={kwargs!r}")
        self._index += 1
        if error is not None:
            # 重建异常，避免重复回放时共享 traceback。
            if isinstance(error, TraceReplayError):
                raise TraceReplayError(str(error))
            raise type(error)(*error.args)
        return result

    def assert_exhausted(self) -> None:
        if self._index != len(self._calls):
            remaining = self._calls[self._index :]
            names = [c[0] for c in remaining[:8]]
            raise TraceExhausted(f"场景提前结束：还有 {len(remaining)} 次录制调用未回放: {names}")

    def __enter__(self) -> "ReplayDevice":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if exc_type is None:
            self.assert_exhausted()
        return False


class VirtualClock:
    """可预测的虚拟时钟；sleep 立即返回并推进 time.time / time.monotonic。"""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.start = float(start)
        self.now = float(start)
        self._lock = threading.Lock()
        self.sleeps: list[float] = []

    def time(self) -> float:
        with self._lock:
            return self.now

    def monotonic(self) -> float:
        with self._lock:
            return self.now

    def sleep(self, seconds: float) -> None:
        value = float(seconds)
        if value < 0 or not math.isfinite(value):
            raise ValueError("sleep length must be non-negative")
        with self._lock:
            self.sleeps.append(value)
            self.now += value

    @contextmanager
    def activate(self) -> Iterator["VirtualClock"]:
        with ExitStack() as stack:
            stack.enter_context(patch("time.time", self.time))
            stack.enter_context(patch("time.sleep", self.sleep))
            stack.enter_context(patch("time.monotonic", self.monotonic))
            yield self
