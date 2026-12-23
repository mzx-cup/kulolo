import unittest
from unittest.mock import Mock, patch
from app.devices.phone_ctl import UiError
from app.devices.sms_mock import build_script, require_root
import app.devices.sms_mock as sms_mock
from app.scenarios.scenario_train_sms import booking_body
import datetime as dt


class SmsMockTest(unittest.TestCase):
    def test_only_own_bulk_skipped_message_is_written_once_more(self):
        dev, runner = Mock(), Mock()
        dev.shell.side_effect = ["bulk-import skipped dispatch, lastSmsId 460->485, maxId=485", "candidates=1 dispatched=1 maxId=486"]
        with patch.object(sms_mock, "insert_sms", side_effect=["_id=485", "_id=486"]) as write, patch.object(sms_mock.time, "sleep"):
            self.assertEqual(sms_mock.insert_for_perception(dev, runner, sender="95530", body="same", writer="skill"), "_id=486")
            self.assertEqual(write.call_count, 2)
            self.assertEqual(write.call_args_list[0], write.call_args_list[1])

    def test_rules_or_quota_failure_never_rewrites_sms(self):
        dev, runner = Mock(), Mock()
        for log in ("dispatched=1 maxId=485 DayCountAbility: value=2 count=2", "bulk-import skipped dispatch, maxId=484"):
            dev.shell.return_value = log
            with patch.object(sms_mock, "insert_sms", return_value="_id=485") as write, patch.object(sms_mock.time, "sleep"):
                sms_mock.insert_for_perception(dev, runner, sender="95530", body="same")
                write.assert_called_once()

    def test_utf8_script_has_inbox_fields_and_escaped_colon(self):
        script = build_script("12306", "【12306】谢淼改签成功,11月26日G14次,上海虹桥站11:00开。")
        self.assertIn("谢淼改签成功", script.encode("utf-8").decode("utf-8"))
        self.assertIn("11\\:00", script)
        for field in ("date_sent:l:$NOW", "seen:i:0", "type:i:1", "restricted:i:0"):
            self.assertIn(field, script)
        self.assertIn("content://sms/inbox", script)

    def test_shell_input_rejected(self):
        with self.assertRaises(UiError):
            build_script("12306; reboot", "test")
        with self.assertRaises(UiError):
            build_script("12306", "it's a test")

    def test_non_root_does_not_proceed(self):
        dev = Mock()
        dev.shell.return_value = "uid=2000(shell) gid=2000(shell)"
        with self.assertRaises(UiError):
            require_root(dev)

    def test_change_uses_new_trip_template(self):
        body = booking_body("G14", "上海虹桥", dt.datetime(2026, 11, 26, 11), True)
        self.assertIn("改签成功,11月26日G14次,上海虹桥站11:00开。", body)


if __name__ == "__main__":
    unittest.main()
