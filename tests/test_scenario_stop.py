import threading
import unittest
from unittest.mock import Mock, patch

from app.runtime import context, runner
from app.devices.phone_ctl import Device, ScenarioStopped


class StopTests(unittest.TestCase):
    def test_stop_before_worker_starts(self):
        session = context.Session("offline-stop")
        session.run["running"] = True
        session.ctrl.update(stop=True, paused=False)
        with patch.dict(context._SESSIONS, {session.serial: session}), \
                patch.object(runner.run_history, "record_run"), \
                patch.object(runner, "get_device") as get_device:
            runner._run_scenario(session.serial, "birthday", {})
            get_device.assert_not_called()
        self.assertFalse(session.run["running"])
        self.assertEqual(session.run["error"], "用户结束场景")

    def test_paused_stop_survives_retry_handler(self):
        dev = Device.__new__(Device)
        dev.control = dict(paused=True, stop=False)
        def stop(_):
            dev.control.update(paused=False, stop=True)
        with patch("app.devices.phone_ctl.time.sleep", side_effect=stop), self.assertRaises(ScenarioStopped):
            try:
                dev._ctl_sleep(30)
            except Exception:
                self.fail("取消被普通错误重试捕获")

    def test_shell_and_cleanup(self):
        dev = Device.__new__(Device)
        dev.control = dict(stop=False)
        dev.d = Mock()
        dev.shell("test")
        dev.d.shell.assert_called_once_with("test", timeout=15.0)
        dev.control["stop"] = True
        with self.assertRaises(ScenarioStopped):
            try:
                dev.shell("blocked")
            finally:
                dev.shell("cleanup")
        self.assertEqual(dev.d.shell.call_count, 2)
        dev.d.shell.assert_called_with("cleanup")

    def test_other_worker_unaffected(self):
        dev = Device.__new__(Device)
        dev.control = dict(stop=True, owner=threading.get_ident() + 1)
        self.assertEqual(dev._ctl_gate(), 0.0)
