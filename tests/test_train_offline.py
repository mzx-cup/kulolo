import datetime as dt
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app.scenarios.scenario_train_gate_api as api
import app.scenarios.scenario_train_sms as sms
import app.domain.train_quota as train_quota
import app.domain.trip_environment as trip_environment
from app.devices.phone_ctl import UiError


DAY = dt.date(2026, 12, 18)
FAILED = {"code": 0, "message": "成功",
          "data": {"status": "FAILED", "message": "火车正晚点接口未启用", "trains": None}}


class CloudOutageTest(unittest.TestCase):
    def test_empty_trains_with_failed_status_is_a_cloud_outage(self):
        with self.assertRaises(api.CloudTrainUnavailable):
            api.select_train(FAILED, "G12", DAY.isoformat())

    def test_working_response_without_the_train_stays_a_plain_error(self):
        response = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G2", "schDeptime": "2026-12-18 10:00"}]}}
        with self.assertRaises(UiError) as ctx:
            api.select_train(response, "G12", DAY.isoformat())
        self.assertNotIsInstance(ctx.exception, api.CloudTrainUnavailable)

    def test_gate_picker_does_not_swallow_the_outage(self):
        with patch.object(api, "post", return_value=FAILED):
            with self.assertRaises(api.CloudTrainUnavailable):
                api.select_gate_trip(DAY, Mock(), production=True)

    def test_quota_next_trip_does_not_swallow_the_outage(self):
        rows = [[{"no": "G12", "from_station": "上海虹桥"}]]
        with patch.object(train_quota, "post", return_value=FAILED), \
             patch.object(train_quota.train_routes, "candidate_batches", return_value=rows):
            with self.assertRaises(api.CloudTrainUnavailable):
                train_quota._next_trip("train_first_show", {}, DAY, Mock(), production=True)

    def test_sms_trip_selection_does_not_swallow_the_outage(self):
        rows = [[{"no": "G12", "from_station": "上海虹桥"}]]
        with patch.object(sms.train_routes, "candidate_batches", return_value=rows), \
             patch.object(sms, "query_trip", side_effect=api.CloudTrainUnavailable("云端不可用")):
            with self.assertRaises(api.CloudTrainUnavailable):
                sms.select_sms_trip(DAY, Mock(), kind="first", production=True)


class OfflineTripTest(unittest.TestCase):
    def _dev(self, now_text):
        dev = Mock()
        dev.shell.return_value = now_text
        return dev

    def _assert_window_inside_the_day(self, depart):
        write_at = depart - dt.timedelta(minutes=sms.WRITE_LEAD_MINUTES)
        self.assertEqual(write_at.date(), DAY)
        self.assertEqual(depart.date(), DAY)

    def test_depart_is_four_hours_ahead_rounded_to_ten_minutes(self):
        number, station, depart = sms.offline_trip(self._dev("2026-12-18 12:03:44"), DAY, Mock())
        self.assertEqual((number, station), ("G12", "上海虹桥"))
        self.assertEqual(depart, dt.datetime(2026, 12, 18, 16, 10))
        self._assert_window_inside_the_day(depart)

    def test_late_evening_is_clamped_inside_the_test_day(self):
        _, _, depart = sms.offline_trip(self._dev("2026-12-18 21:40:00"), DAY, Mock())
        self.assertEqual(depart, dt.datetime(2026, 12, 18, 23, 30))
        self._assert_window_inside_the_day(depart)

    def test_device_clock_on_another_day_falls_back_to_midnight(self):
        _, _, depart = sms.offline_trip(self._dev("2026-12-19 09:00:00"), DAY, Mock())
        self.assertEqual(depart, dt.datetime(2026, 12, 18, 4, 0))
        self._assert_window_inside_the_day(depart)

    def test_user_supplied_train_is_kept(self):
        number, station, depart = sms.offline_trip(
            self._dev("2026-12-18 08:00:00"), DAY, Mock(), number="g2", station="北京南")
        self.assertEqual((number, station, depart), ("G2", "北京南", dt.datetime(2026, 12, 18, 12, 0)))


class WaitParsedTest(unittest.TestCase):
    def _dev(self, *lines):
        dev = Mock()
        dev.shell.return_value = "\n".join(lines)
        return dev

    def test_saved_trip_counts_without_parse_train_status(self):
        dev = self._dev(
            "saveTrainData: departTime=1797580800000 size=1",
            "saveTrainData:trainNo=G12 senderId=12306",
            "refreshTrainStatus:trainNo=G12 departTime=1797580800000 boardingStation=上海虹桥",
            "fetchTrainStatus:onSuccess status=FAILED depdate=2026-12-18")
        r = Mock()
        with patch.object(sms, "pause"):
            self.assertTrue(sms.wait_parsed(dev, r, "G12", dt.datetime(2026, 12, 18, 16, 0)))
        self.assertTrue(any("不含检票口" in str(call.args[0]) for call in r.ok.call_args_list))

    def test_has_cache_still_raises_when_not_allowed(self):
        dev = self._dev("saveTrainData:has cache trainNo=G12 departTime=1797580800000")
        with patch.object(sms, "pause"):
            with self.assertRaises(UiError):
                sms.wait_parsed(dev, Mock(), "G12", dt.datetime(2026, 12, 18, 16, 0))

    def test_parse_train_status_still_wins_when_present(self):
        dev = self._dev(
            'parseTrainStatus: data={"train_no":"G12","sch_dep":"2026-12-18 16:00","gate":"1A1B"}')
        r = Mock()
        with patch.object(sms, "pause"):
            self.assertTrue(sms.wait_parsed(dev, r, "G12", dt.datetime(2026, 12, 18, 16, 0)))
        self.assertTrue(any("查询到车次状态" in str(call.args[0]) for call in r.ok.call_args_list))


class RunFallbackTest(unittest.TestCase):
    DEPART = dt.datetime(2026, 12, 18, 16, 10)

    def _runner(self):
        r = Mock()
        r._no = 3
        r.confirm.return_value = True
        return r

    def _patches(self, runner, kind="first", **extra):
        stack = [
            patch.object(sms, "Runner", return_value=runner),
            patch.object(sms, "require_root"),
            patch.object(sms, "ensure_fans_pipeline"),
            patch.object(trip_environment, "ensure_prod_cloud"),
            patch.object(sms, "device_date", return_value=DAY),
            patch.object(sms, "_prepare"),
            patch.object(sms, "set_clock"),
            patch.object(sms, "write_and_parse"),
            patch.object(sms, "dispatch"),
            patch.object(sms, "watch", return_value=SimpleNamespace(texts=("G12", "上海虹桥"))),
        ]
        return stack

    def test_first_falls_back_to_an_offline_trip_when_the_cloud_is_down(self):
        runner = self._runner()
        outage = api.CloudTrainUnavailable("云端火车正晚点接口不可用：火车正晚点接口未启用")
        with patch.object(sms, "Runner", return_value=runner), \
             patch.object(sms, "require_root"), patch.object(sms, "ensure_fans_pipeline"), \
             patch.object(trip_environment, "ensure_prod_cloud"), \
             patch.object(sms, "device_date", return_value=DAY), \
             patch.object(sms, "select_sms_trip", side_effect=outage), \
             patch.object(sms, "offline_trip",
                          return_value=("G12", "上海虹桥", self.DEPART)) as offline, \
             patch.object(sms, "_prepare"), patch.object(sms, "set_clock"), \
             patch.object(sms, "write_and_parse"), patch.object(sms, "dispatch"), \
             patch.object(sms, "watch", return_value=SimpleNamespace(texts=("G12", "上海虹桥"))):
            result = sms.run(dev=Mock(), kind="first", wait_sec=5)
        offline.assert_called_once()
        self.assertTrue(result["ok"])
        self.assertEqual(result["train_no"], "G12")
        self.assertTrue(any("离线兜底" in str(call.args[0]) for call in runner.step.call_args_list))

    def test_strict_mode_reports_the_real_cloud_reason(self):
        outage = api.CloudTrainUnavailable("云端火车正晚点接口不可用：火车正晚点接口未启用")
        with patch.object(sms, "Runner", return_value=self._runner()), \
             patch.object(sms, "require_root"), patch.object(sms, "ensure_fans_pipeline"), \
             patch.object(trip_environment, "ensure_prod_cloud"), \
             patch.object(sms, "device_date", return_value=DAY), \
             patch.object(sms, "select_sms_trip", side_effect=outage), \
             patch.object(sms, "offline_trip") as offline:
            with self.assertRaises(UiError) as ctx:
                sms.run(dev=Mock(), kind="first", offline_fallback="0")
        offline.assert_not_called()
        self.assertIn("火车正晚点接口未启用", str(ctx.exception))

    def test_change_never_falls_back(self):
        outage = api.CloudTrainUnavailable("云端火车正晚点接口不可用：火车正晚点接口未启用")
        with patch.object(sms, "Runner", return_value=self._runner()), \
             patch.object(sms, "require_root"), patch.object(sms, "ensure_fans_pipeline"), \
             patch.object(trip_environment, "ensure_prod_cloud"), \
             patch.object(sms, "device_date", return_value=DAY), \
             patch.object(sms, "select_sms_trip", side_effect=outage), \
             patch.object(sms, "offline_trip") as offline:
            with self.assertRaises(UiError) as ctx:
                sms.run(dev=Mock(), kind="change")
        offline.assert_not_called()
        self.assertIn("改签", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
