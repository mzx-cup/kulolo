"""设备状态账本：显式 restore/keep、逆序幂等收尾与电量场景回放。"""
from __future__ import annotations

import copy
import unittest
from pathlib import Path

from app.devices.device_trace import ReplayDevice, VirtualClock, load_trace
from app.devices.state_ledger import DeviceStateLedger, LedgerError, current_ledger, ledger_scope
from app.scenarios import scenario_battery
from app.scenarios.scenario_birthday import Runner

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "device_traces" / "battery_home.json"


class StateLedgerTests(unittest.TestCase):
    def test_track_emits_pending_and_finish_runs_restore_in_reverse_order(self):
        events = []
        calls = []
        ledger = DeviceStateLedger(serial="S", scenario_id="demo", emit=events.append)
        ledger.track("first", "第一项", lambda: calls.append("undo-first"))
        ledger.track("second", "第二项", lambda: calls.append("undo-second"))
        self.assertEqual(calls, [])
        self.assertEqual([(e["action"], e["key"], e["status"]) for e in events], [
            ("track", "first", "pending"), ("track", "second", "pending")])
        self.assertTrue(all(e["t"] == "state" for e in events))

        results = ledger.finish()
        self.assertEqual(calls, ["undo-second", "undo-first"])
        self.assertEqual([(r["key"], r["status"], r["ok"]) for r in results], [
            ("second", "restored", True), ("first", "restored", True)])
        self.assertEqual([e["status"] for e in ledger.entries()], ["restored", "restored"])
        self.assertTrue(ledger.finished)
        # 幂等：重复 close 不重复执行回调、不重复发事件。
        before = len(events)
        self.assertEqual(ledger.finish(), results)
        self.assertEqual(calls, ["undo-second", "undo-first"])
        self.assertEqual(len(events), before)

    def test_failed_restore_is_recorded_and_later_entries_still_run(self):
        events = []
        calls = []
        ledger = DeviceStateLedger(emit=events.append)

        def broken():
            calls.append("undo-broken")
            raise RuntimeError("adb denied")

        ledger.track("first", "先登记", lambda: calls.append("undo-first"))
        ledger.track("broken", "恢复会失败", broken)
        ledger.track("third", "最后登记", lambda: calls.append("undo-third"))
        results = ledger.finish()
        self.assertEqual(calls, ["undo-third", "undo-broken", "undo-first"])
        self.assertEqual([(r["key"], r["status"], r["ok"]) for r in results], [
            ("third", "restored", True), ("broken", "failed", False), ("first", "restored", True)])
        failed = results[1]
        self.assertIn("RuntimeError: adb denied", failed["detail"])
        self.assertEqual(ledger.entries()[1]["status"], "failed")
        emitted = [e for e in events if e["action"] == "restore"]
        self.assertEqual([e["ok"] for e in emitted], [True, False, True])

    def test_keep_skips_restore_and_restore_switches_back(self):
        events = []
        calls = []
        ledger = DeviceStateLedger(emit=events.append)
        ledger.track("bright", "保持亮屏", lambda: calls.append("bright-off"))
        ledger.track("mode", "保持模式", lambda: calls.append("mode-reset"), policy="keep", reason="有意留下")
        self.assertEqual(ledger.entries()[1]["status"], "kept")
        ledger.keep("bright", reason="用户要求保持")
        self.assertEqual(ledger.entries()[0]["policy"], "keep")
        self.assertEqual(ledger.finish(), [])
        self.assertEqual(calls, [])
        self.assertEqual([e["status"] for e in ledger.entries()], ["kept", "kept"])

        calls.clear()
        other = DeviceStateLedger()
        other.track("x", "X", lambda: calls.append("x-restored"))
        other.keep("x", reason="先保留")
        other.restore("x", reason="失败时继续恢复")
        self.assertEqual(other.finish()[0]["key"], "x")
        self.assertEqual(calls, ["x-restored"])

        keep_only = DeviceStateLedger()
        keep_only.track("y", "Y", policy="keep")
        with self.assertRaises(LedgerError):
            keep_only.restore("y")
        self.assertEqual(keep_only.finish(), [])

    def test_track_is_idempotent_per_key_and_closed_ledger_rejects_new_work(self):
        events = []
        calls = []
        ledger = DeviceStateLedger(emit=events.append)
        ledger.track("battery", "电池", lambda: calls.append("first"))
        ledger.track("battery", "重复登记不应覆盖回调", lambda: calls.append("second"), policy="keep")
        self.assertEqual(len([e for e in events if e["action"] == "track"]), 1)
        self.assertEqual(ledger.entries()[0]["policy"], "restore")
        self.assertEqual(ledger.finish()[0]["key"], "battery")
        self.assertEqual(calls, ["first"])
        with self.assertRaises(LedgerError):
            ledger.track("late", "太晚了", lambda: calls.append("late"))
        with self.assertRaises(LedgerError):
            ledger.keep("battery")
        with self.assertRaises(LedgerError):
            ledger.restore("battery")
        self.assertEqual(calls, ["first"])

    def test_usage_errors_are_explicit(self):
        ledger = DeviceStateLedger()
        for key, title, restore, policy in [
            ("", "T", lambda: None, "restore"),
            ("k", "", lambda: None, "restore"),
            ("k", "T", None, "restore"),
            ("k", "T", lambda: None, "unknown"),
        ]:
            with self.assertRaises(LedgerError):
                ledger.track(key, title, restore, policy=policy)
        with self.assertRaises(LedgerError):
            ledger.keep("missing")
        with self.assertRaises(LedgerError):
            ledger.restore("missing")
        self.assertEqual(ledger.entries(), [])

    def test_emitter_failure_cannot_block_device_restore(self):
        calls = []

        def broken_emit(_event):
            raise OSError("log sink closed")

        ledger = DeviceStateLedger(emit=broken_emit)
        ledger.track("battery", "电池", lambda: calls.append("reset"))
        self.assertEqual(ledger.finish()[0]["status"], "restored")
        self.assertEqual(calls, ["reset"])

    def test_runner_shares_one_ledger_through_scope_without_touching_control(self):
        class FakeDev:
            serial = "DEV-1"

        events = []
        control = {"paused": False, "stop": False}
        dev = FakeDev()
        # 作用域外直接构造的 Runner 自带一本账本，不污染 control。
        standalone = Runner(dev, emit=events.append, control=control)
        self.assertEqual(control, {"paused": False, "stop": False})
        self.assertIsInstance(standalone.ledger, DeviceStateLedger)

        shared = DeviceStateLedger(serial="DEV-1", emit=events.append)
        with ledger_scope(shared):
            self.assertIs(current_ledger(), shared)
            runner = Runner(dev, emit=events.append, control=control)
            self.assertIs(runner.ledger, shared)
            nested = Runner(dev, emit=events.append, control=control)
            self.assertIs(nested.ledger, shared)
            self.assertEqual(control, {"paused": False, "stop": False})
            runner.track("auto_time", "自动校时", lambda: events.append({"undo": "auto_time"}))
            runner.track("locale", "系统语言", policy="keep", reason="按要求保持")
            runner.keep("auto_time", reason="成功后保留")
        self.assertIsNone(current_ledger())
        self.assertEqual(shared.finish(), [])
        self.assertEqual([e["policy"] for e in shared.entries()], ["keep", "keep"])
        self.assertEqual([e["action"] for e in events if e["t"] == "state"],
                         ["track", "track", "keep"])
        self.assertIsNot(runner.ledger, standalone.ledger)

    def test_scope_restores_outer_binding_when_scenario_raises(self):
        outer = DeviceStateLedger()
        inner = DeviceStateLedger()
        with ledger_scope(outer):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                with ledger_scope(inner):
                    self.assertIs(current_ledger(), inner)
                    raise RuntimeError("boom")
            self.assertIs(current_ledger(), outer)
        self.assertIsNone(current_ledger())


class BatteryLedgerIntegrationTests(unittest.TestCase):
    def test_battery_replay_records_explicit_restore_and_keeps(self):
        trace = load_trace(FIXTURE)
        events = []
        replay = ReplayDevice(trace)
        with VirtualClock().activate(), replay:
            result = scenario_battery.run(dev=replay, emit=events.append, wait_sec=20)
        self.assertTrue(result["ok"])
        states = [e for e in events if e.get("t") == "state"]
        self.assertEqual([(e["action"], e["key"], e["policy"], e["status"]) for e in states], [
            ("track", "stayon", "restore", "pending"),
            ("track", "low_power", "keep", "kept"),
            ("track", "battery", "restore", "pending"),
            ("restore", "battery", "restore", "restored"),
            ("restore", "stayon", "restore", "restored"),
        ])
        restore_events = [e for e in events if e.get("t") == "state" and e.get("action") == "restore"]
        self.assertTrue(all(e.get("ok") is True for e in restore_events))

    def test_battery_exception_still_restores_battery_and_stayon_through_ledger(self):
        trace = copy.deepcopy(load_trace(FIXTURE))
        target = next(c for c in trace["calls"] if c["method"] == "shell"
                      and c["args"] == {"$tuple": ["date '+%Y-%m-%d %H:%M:%S'"]})
        target.pop("result")
        target["error"] = {"module": "builtins", "name": "RuntimeError", "message": "injected date failure"}
        events = []
        replay = ReplayDevice(trace)
        clock = VirtualClock()
        with clock.activate(), replay:
            with self.assertRaisesRegex(RuntimeError, "injected date failure"):
                scenario_battery.run(dev=replay, emit=events.append, wait_sec=20)
        # 异常后收尾仍按录制回放完：battery reset -> dumpsys battery -> stayon(False)。
        self.assertEqual(replay.remaining, 0)
        self.assertEqual(replay.position, len(trace["calls"]))
        states = [e for e in events if e.get("t") == "state"]
        restores = [(e["key"], e["status"], e["ok"]) for e in states if e["action"] == "restore"]
        self.assertEqual(restores, [("battery", "restored", True), ("stayon", "restored", True)])
        self.assertFalse(any(e["action"] == "restore" and e["key"] == "low_power" for e in states))
        logs = [str(e.get("msg", "")) for e in events if e.get("t") == "log"]
        self.assertTrue(any("已还原电池读数" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
