import unittest
from unittest.mock import Mock, patch

from app import server
from app.runtime import context, registry


class DuplicateSerialTests(unittest.TestCase):
    def setUp(self):
        self.devices = [("ABC123", "device"), ("ABC123", "device")]
        self.handler = Mock()
        self.handler._json.side_effect = lambda data, *args: data
        self.handler._body.return_value = {"serial": "ABC123"}
        self.sessions = {}
        values = (("_adb_devs", lambda: self.devices),
                  ("_find_scrcpy_async", lambda: ""),
                  ("_last_devs_seen", 0), ("_selected", None),
                  ("_SESSIONS", self.sessions))
        # server.Handler 与 context.get_device 各持有同名全局；两边都打补丁，
        # _SESSIONS 共享同一个 dict，避免测试隔离失效。
        for mod in (server, context):
            for name, value in values:
                if hasattr(mod, name):
                    self.enterContext(patch.object(mod, name, value))

    def test_status_and_disconnect(self):
        with patch.object(server.card_gallery, "list_all", return_value={}), \
                patch.object(server.card_gallery, "list_by_serial", return_value={}):
            status = server.Handler._status(self.handler)
            self.assertFalse(status["connected"])
            self.assertEqual(status["devices"], [])
            self.assertIn("ABC123（2 台）", status["snWarning"])
            self.assertIn("修改", status["error"])
            self.devices.clear()
            self.assertFalse(server.Handler._status(self.handler)["snWarning"])

    def test_block_selection_and_start(self):
        self.assertIn("SN", server.Handler._set_device(self.handler)["error"])
        response = server.Handler._start(self.handler, next(iter(registry.SCENARIOS_BY_ID)))
        self.assertIn("SN", response["error"])
        self.assertFalse(self.sessions)

    def test_unique_device_stays_available(self):
        self.devices.append(("XYZ", "device"))
        with patch.object(context, "Device", side_effect=lambda serial, log: serial):
            with self.assertRaisesRegex(context.UiError, "SN"):
                context.get_device("ABC123")
            self.assertEqual(context.get_device(), "XYZ")
            self.devices.pop(1)
            self.assertEqual(context.get_device("ABC123"), "ABC123")

    def test_unauthorized_duplicate(self):
        self.devices[1] = ("ABC123", "unauthorized")
        with self.assertRaisesRegex(context.UiError, "SN"):
            context.get_device()
