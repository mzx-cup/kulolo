import unittest
import datetime as dt
from unittest.mock import patch, Mock
from types import SimpleNamespace

import scenario_train_gate_api as api
from phone_ctl import UiError


class TrainGateApiTest(unittest.TestCase):
    def test_cached_trip_enters_main_window_without_waiting_for_sms_refetch(self):
        response = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口12A12B"}]}}
        updated = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口14A14B"}]}}
        dev = Mock()
        dev.screenshot_png.return_value = b"test-png"
        counter = 0
        def shell(cmd):
            nonlocal counter
            if "TAB.TrainChinaUtils" in cmd:
                counter += 1
                if counter == 1:
                    return "saveTrainData:has cache trainNo=G796 departTime=1795675200000"
                return 'parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":"12A12B"}'
            return ""
        dev.shell.side_effect = shell
        hit = SimpleNamespace(texts=("G796", "14A14B", "变更"), text="G796 14A14B 变更")
        def pause(runner, seconds):
            self.assertEqual(seconds, 61, "已有缓存不应等待短信重新发起网络请求")
        with patch.object(api, "require_device_network"), patch.object(api, "ensure_test_environment"), \
             patch.object(api, "ensure_write_sms"), patch.object(api, "_prepare"), \
             patch.object(api.card_inject, "resolve_channel"), patch.object(api, "dispatch"), \
             patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(api, "set_system_datetime") as clock, patch.object(api, "insert_sms"), \
             patch.object(api, "post", side_effect=[response, {"code": 0}, updated]), \
             patch.object(api, "pause", side_effect=pause), \
             patch.object(api.card_probe, "find_card_fast", return_value=hit):
            result = api.run(dev, train_no="G796", new_gate="检票口14A14B")
        self.assertTrue(result["ok"])
        self.assertEqual([(c.args[3], c.args[4]) for c in clock.call_args_list], [(11, 39), (11, 40), (13, 9)])
        self.assertFalse(any("CLEAR_TRAIN" in str(c) for c in dev.shell.call_args_list))

    def test_changed_card_needs_trip_gate_and_chip(self):
        def hit(*texts):
            return SimpleNamespace(texts=texts, text=" / ".join(texts))
        self.assertTrue(api.is_changed_card(hit("G796", "13A13B", "变更"), "G796", "检票口13A13B"))
        self.assertFalse(api.is_changed_card(hit("G796", "13A13B", "检票口"), "G796", "13A13B"))
        self.assertFalse(api.is_changed_card(hit("G796", "12A12B", "变更"), "G796", "13A13B"))
        self.assertFalse(api.is_changed_card(hit("G12", "13A13B", "变更"), "G796", "13A13B"))

    def test_departure_must_match_requested_date(self):
        response = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40"}]}}
        _, depart = api.select_train(response, "G796", "2026-11-26")
        self.assertEqual(depart.hour, 14)
        with self.assertRaises(UiError):
            api.select_train(response, "G796", "2026-11-27")

    def test_business_error_is_not_http_success(self):
        with patch.object(api.urllib.request, "urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = b'{"code":403,"message":"denied"}'
            with self.assertRaises(UiError):
                api.post("/api/train/status", {})


if __name__ == "__main__":
    unittest.main()
