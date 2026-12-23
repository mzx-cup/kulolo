"""设备交互录制/回放与虚拟时钟的离线测试。"""
from __future__ import annotations

import json
import tempfile
import time as real_time
import unittest
from pathlib import Path

from app.devices.device_trace import (
    RecordingDevice,
    ReplayDevice,
    TraceEncodeError,
    TraceExhausted,
    TraceFormatError,
    TraceMismatch,
    TraceReplayError,
    VirtualClock,
    load_trace,
)
from app.devices.phone_ctl import DailyQuotaFull, Node, ScenarioStopped, UiError
from app.scenarios import scenario_battery

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "device_traces" / "battery_home.json"


class StubPhone:
    def __init__(self):
        self.log = lambda *_a, **_k: None

    def echo(self, text, *, tag=None):
        return f"reply:{text}:{tag}"

    def node(self):
        return Node({"text": "秘密文案", "resource-id": "pkg:id/title"})

    def binary(self):
        return b"\x00\xffdata"

    def marked(self):
        raise UiError("设备侧出错")

    def cancelled(self):
        raise ScenarioStopped("已停止")

    def quota(self):
        raise DailyQuotaFull("今日额度已满")

    def opaque(self):
        return object()


class RecordingReplayTests(unittest.TestCase):
    def _record(self):
        stub = StubPhone()
        rec = RecordingDevice(stub, redact={"my-secret": "<secret>", "秘密文案": "<redacted>"})
        self.assertEqual(rec.echo("my-secret", tag="token=my-secret"), "reply:my-secret:token=my-secret")
        node = rec.node()
        self.assertEqual(node.text, "秘密文案")  # 录制不改变真实返回值
        self.assertEqual(rec.binary(), b"\x00\xffdata")
        for name, exc_type in (("marked", UiError), ("cancelled", ScenarioStopped), ("quota", DailyQuotaFull)):
            with self.assertRaises(exc_type) as cm:
                getattr(rec, name)()
            self.assertEqual(str(cm.exception), {"marked": "设备侧出错", "cancelled": "已停止", "quota": "今日额度已满"}[name])
        return rec.to_trace({"serial": "my-secret", "nested": ["秘密文案", {"k": "my-secret"}]})

    def test_roundtrip_values_errors_and_redaction(self):
        trace = self._record()
        blob = json.dumps(trace, ensure_ascii=False)
        self.assertNotIn("my-secret", blob)
        self.assertNotIn("秘密文案", blob)
        self.assertEqual(trace["metadata"], {"serial": "<secret>", "nested": ["<redacted>", {"k": "<secret>"}]})
        self.assertEqual(trace["version"], 1)
        replay = ReplayDevice(json.loads(blob))
        with replay:
            self.assertEqual(replay.echo("<secret>", tag="token=<secret>"), "reply:<secret>:token=<secret>")
            self.assertEqual(replay.node(), Node({"text": "<redacted>", "resource-id": "pkg:id/title"}))
            self.assertEqual(replay.binary(), b"\x00\xffdata")
            with self.assertRaises(UiError) as cm:
                replay.marked()
            self.assertEqual(str(cm.exception), "设备侧出错")
            with self.assertRaises(ScenarioStopped):
                replay.cancelled()
            with self.assertRaises(DailyQuotaFull):
                replay.quota()
        self.assertEqual(replay.position, 6)
        self.assertEqual(replay.remaining, 0)

    def test_exhausted_when_scenario_keeps_calling(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("only")
        replay = ReplayDevice(rec.to_trace())
        self.assertEqual(replay.echo("only"), "reply:only:None")
        with self.assertRaises(TraceExhausted) as cm:
            replay.echo("only")
        self.assertIn("trace 已耗尽", str(cm.exception))
        self.assertEqual(replay.position, 1)

    def test_premature_exit_asserts_remaining_calls(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("one")
        rec.binary()
        replay = ReplayDevice(rec.to_trace())
        with self.assertRaises(TraceExhausted) as cm:
            with replay:
                replay.echo("one")
        self.assertIn("还有 1 次录制调用未回放", str(cm.exception))
        self.assertEqual(replay.remaining, 1)
        replay.binary()
        replay.assert_exhausted()

    def test_argument_method_and_order_drift_are_explicit(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("a", tag="t")
        rec.binary()
        trace = rec.to_trace()
        replay = ReplayDevice(trace)
        with self.assertRaises(TraceMismatch) as cm:
            replay.echo("b", tag="t")
        self.assertIn("参数不一致", str(cm.exception))
        self.assertEqual(replay.position, 0)
        self.assertEqual(replay.echo("a", tag="t"), "reply:a:t")
        with self.assertRaises(TraceMismatch) as cm:
            replay.node()
        self.assertIn("录制为 binary，回放为 node", str(cm.exception))
        self.assertEqual(replay.position, 1)

    def test_nonstrict_args_ignores_argument_drift(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("a")
        replay = ReplayDevice(rec.to_trace(), strict_args=False)
        self.assertEqual(replay.echo("different"), "reply:a:None")
        replay.assert_exhausted()

    def test_unsupported_return_type_is_rejected_at_record_time(self):
        rec = RecordingDevice(StubPhone())
        with self.assertRaises(TraceEncodeError) as cm:
            rec.opaque()
        self.assertIn("无法录制类型", str(cm.exception))
        self.assertEqual(rec.recorded_calls, [])

    def test_raw_device_and_format_errors(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("x")
        replay = ReplayDevice(rec.to_trace())
        with self.assertRaises(TraceReplayError) as cm:
            _ = replay.d
        self.assertIn("禁止回放访问 dev.d", str(cm.exception))
        with self.assertRaises(TraceFormatError):
            ReplayDevice({"version": 99, "metadata": {}, "calls": []})
        with self.assertRaises(TraceFormatError):
            ReplayDevice({"version": 1, "metadata": {}, "calls": [{"method": "x", "args": [], "kwargs": {}, "result": 1, "error": {}}]})
        with self.assertRaises(TraceFormatError):
            ReplayDevice({"version": 1, "metadata": {}, "calls": [{"method": "x", "args": [], "kwargs": {}}]})
        with self.assertRaises(TraceFormatError):
            ReplayDevice({"version": 1, "metadata": {}, "calls": [{"method": "x", "args": 1, "kwargs": {}, "result": 1}]})
        with self.assertRaises(TraceFormatError):
            load_trace(FIXTURE.with_name("does-not-exist.json"))

    def test_untrusted_error_module_is_not_imported(self):
        evil = {"version": 1, "metadata": {}, "calls": [{
            "method": "shell", "args": ["id"], "kwargs": {},
            "error": {"module": "os", "name": "system", "message": "echo SHOULD_NOT_RUN"},
        }]}
        replay = ReplayDevice(evil)
        with self.assertRaises(TraceReplayError) as cm:
            replay.shell("id")
        self.assertIn("os.system", str(cm.exception))
        self.assertEqual(replay.position, 1)

    def test_save_and_load_roundtrip(self):
        rec = RecordingDevice(StubPhone())
        rec.echo("保存")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "nested" / "trace.json"
            saved = rec.save(path, {"scenario": "unit"})
            self.assertEqual(saved, path)
            self.assertTrue(path.read_text(encoding="utf-8").endswith("\n"))
            loaded = load_trace(path)
            self.assertEqual(loaded["metadata"], {"scenario": "unit"})
            self.assertEqual(list(Path(td, "nested").glob("*.tmp")), [])


class VirtualClockTests(unittest.TestCase):
    def test_patched_time_advances_without_wall_wait(self):
        clock = VirtualClock(1000.0)
        wall = real_time.perf_counter()
        with clock.activate():
            self.assertEqual(real_time.time(), 1000.0)
            self.assertEqual(real_time.monotonic(), 1000.0)
            real_time.sleep(12.5)
            real_time.sleep(0.25)
            self.assertEqual(real_time.time(), 1012.75)
            self.assertEqual(real_time.monotonic(), 1012.75)
        self.assertEqual(clock.sleeps, [12.5, 0.25])
        self.assertLess(real_time.perf_counter() - wall, 1.0)
        self.assertNotEqual(real_time.time(), 1012.75)
        with self.assertRaises(ValueError):
            clock.sleep(-1)


class BatteryScenarioReplayTests(unittest.TestCase):
    def test_battery_scenario_replays_offline_with_virtual_clock(self):
        trace = load_trace(FIXTURE)
        self.assertEqual(trace["metadata"]["scenario"], "battery")
        self.assertEqual(trace["metadata"]["serial"], "<device-serial>")
        self.assertNotIn("1647125633004850", FIXTURE.read_text(encoding="utf-8"))
        events = []
        clock = VirtualClock()
        replay = ReplayDevice(trace)
        wall = real_time.perf_counter()
        with clock.activate(), replay:
            result = scenario_battery.run(dev=replay, emit=events.append, wait_sec=20)
        elapsed_wall = real_time.perf_counter() - wall
        self.assertTrue(result["ok"])
        self.assertTrue(result["card_found"])
        self.assertEqual(result["high_level"], 90)
        self.assertEqual(result["low_level"], 8)
        self.assertEqual(result["device_time_after"], "2026-12-23 15:00:00")
        self.assertEqual(result["steps"], 5)
        self.assertEqual(replay.position, len(trace["calls"]))
        self.assertEqual(replay.remaining, 0)
        methods = [c["method"] for c in trace["calls"]]
        self.assertEqual(methods.count("dump"), 2)
        self.assertEqual(methods.count("swipe"), 1)
        self.assertEqual(clock.sleeps, [c for c in clock.sleeps])
        self.assertGreater(sum(clock.sleeps), 7.0)
        self.assertAlmostEqual(clock.now - clock.start, sum(clock.sleeps), places=6)
        self.assertLess(elapsed_wall, 1.0)
        emitted = [e for e in events if e.get("t") == "step"]
        self.assertGreaterEqual(len(emitted), 5)
        self.assertIn("电量卡", json.dumps(events, ensure_ascii=False))
        shots = [e for e in events if e.get("t") == "shot"]
        self.assertEqual(len(shots), 1)
        self.assertIn("png_b64", shots[0])


if __name__ == "__main__":
    unittest.main()
