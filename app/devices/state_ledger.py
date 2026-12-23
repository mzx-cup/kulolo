"""设备状态账本：把场景对设备的临时改动变成显式的 restore / keep 声明。

目标不是自动知道 adb 改了什么，而是让每一处需要收尾的改动都登记在一次
运行共享的账本里：
  * track(..., restore=callback) —— 默认跑完恢复（逆序执行，单个失败不阻断其它项）；
  * track(..., policy="keep", reason=...) 或 keep(key, reason=...) —— 明确留下；
  * restore(key) —— 运行中改变主意，恢复显式恢复策略。

账本只存回调与元数据，不依赖 runtime/server；UI 通过 emit 的 t="state"
事件看到登记/保留/恢复结果。收尾失败会标记为 failed 并保留错误文本，不会
掩盖原场景的返回值或异常。
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable


class LedgerError(RuntimeError):
    """账本使用错误（重复关闭后登记、未知 key、restore 缺回调等）。"""


@dataclass
class StateEntry:
    key: str
    title: str
    policy: str
    reason: str
    undo: Callable[[], None] | None
    status: str = "pending"
    error: str = ""

    def event(self, action: str, **extra) -> dict:
        out = {
            "t": "state",
            "action": action,
            "key": self.key,
            "title": self.title,
            "policy": self.policy,
            "status": self.status,
            "detail": self.error or self.reason,
        }
        out.update(extra)
        return out


class DeviceStateLedger:
    """一次场景运行期间的设备状态账本。非线程安全（由运行线程独占）。"""

    def __init__(self, *, serial: str = "", scenario_id: str = "", emit=None):
        self.serial = serial
        self.scenario_id = scenario_id
        self._emit = emit
        self._entries: dict[str, StateEntry] = {}
        self._finished = False
        self._results: list[dict] = []

    def _notify(self, event: dict) -> None:
        if self._emit is None:
            return
        try:
            self._emit(event)
        except Exception:
            # 显示层出问题不能阻止设备收拾干净。
            pass

    @property
    def finished(self) -> bool:
        return self._finished

    def entries(self) -> list[dict]:
        """返回当前可序列化的账本快照（不含回调）。"""
        return [
            {"key": e.key, "title": e.title, "policy": e.policy, "reason": e.reason,
             "status": e.status, "error": e.error}
            for e in self._entries.values()
        ]

    def track(
        self,
        key: str,
        title: str,
        restore: Callable[[], None] | None = None,
        *,
        policy: str = "restore",
        reason: str = "",
    ) -> StateEntry:
        """登记一项状态；同一 key 重复登记保持首个回调与决定（幂等）。"""
        if not isinstance(key, str) or not key:
            raise LedgerError("state ledger key must be a non-empty string")
        if not isinstance(title, str) or not title:
            raise LedgerError("state ledger title must be a non-empty string")
        if policy not in ("restore", "keep"):
            raise LedgerError(f"unknown state policy {policy!r}")
        if policy == "restore" and not callable(restore):
            raise LedgerError(f"state {key!r} needs a restore callback")
        if self._finished:
            raise LedgerError("state ledger already finished")
        existing = self._entries.get(key)
        if existing is not None:
            return existing
        entry = StateEntry(
            key=key, title=title, policy=policy, reason=str(reason or ""),
            undo=restore, status="pending" if policy == "restore" else "kept",
        )
        self._entries[key] = entry
        self._notify(entry.event("track"))
        return entry

    def keep(self, key: str, *, reason: str = "") -> StateEntry:
        """明确保留某项状态，不执行它的恢复回调。"""
        if self._finished:
            raise LedgerError("state ledger already finished")
        entry = self._entries.get(key)
        if entry is None:
            raise LedgerError(f"state {key!r} is not tracked")
        entry.policy = "keep"
        entry.status = "kept"
        entry.reason = str(reason or "")
        entry.error = ""
        self._notify(entry.event("keep"))
        return entry

    def restore(self, key: str, *, reason: str = "") -> StateEntry:
        """把已登记项改回「运行结束恢复」；该项必须带恢复回调。"""
        if self._finished:
            raise LedgerError("state ledger already finished")
        entry = self._entries.get(key)
        if entry is None:
            raise LedgerError(f"state {key!r} is not tracked")
        if not callable(entry.undo):
            raise LedgerError(f"state {key!r} has no restore callback")
        entry.policy = "restore"
        entry.status = "pending"
        if reason:
            entry.reason = str(reason)
        entry.error = ""
        self._notify(entry.event("restore"))
        return entry

    def finish(self) -> list[dict]:
        """按登记逆序恢复仍标记 restore 的项；幂等，失败不抛出。"""
        if self._finished:
            return list(self._results)
        self._finished = True
        results: list[dict] = []
        for entry in reversed(list(self._entries.values())):
            if entry.policy == "keep":
                entry.status = "kept"
                continue
            if entry.status in ("restored", "failed"):
                continue
            try:
                assert entry.undo is not None
                entry.undo()
            except Exception as exc:  # noqa: BLE001
                entry.status = "failed"
                entry.error = f"{type(exc).__name__}: {exc}"
                event = entry.event("restore", ok=False)
            else:
                entry.status = "restored"
                entry.error = ""
                event = entry.event("restore", ok=True)
            results.append(event)
            self._notify(event)
        self._results = results
        return list(results)


# 当前运行线程的账本作用域：不往 control 字典里塞私有键，
# 场景在 sce.run 内临时创建的 Runner 仍能自动认领同一本账本。
_CURRENT_LEDGER: ContextVar[DeviceStateLedger | None] = ContextVar(
    "phone_remote_device_state_ledger", default=None)


def current_ledger() -> DeviceStateLedger | None:
    return _CURRENT_LEDGER.get()


@contextmanager
def ledger_scope(ledger: DeviceStateLedger):
    """让作用域内的 Runner 共享 ledger；退出（含异常）即恢复外层绑定。"""
    token = _CURRENT_LEDGER.set(ledger)
    try:
        yield ledger
    finally:
        _CURRENT_LEDGER.reset(token)
