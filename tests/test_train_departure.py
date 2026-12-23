"""火车出发提醒按手机日限逐日重试。全部设备操作都用替身。"""
import datetime as dt
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from app.runtime import context, registry, runner
import app.scenarios.scenario_train_sms as sms
import app.domain.train_quota as train_quota
from app.devices.phone_ctl import DailyQuotaFull


class TrainDepartureTests(unittest.TestCase):
    def test_only_new_daily_rejection_for_train_counts(self):
        dev, runner = Mock(), Mock()
        line = f"filter by limit, intentId={sms.TRAIN_INTENT_ID} 2 in day"
        runner.train_limit_baseline = "old " + line
        for msg in ("old " + line, line.replace("China", "ChinaExtra"), line.replace("day", "month")):
            dev.shell_timeout.return_value = msg
            self.assertFalse(sms._check_dispatch(dev, runner, "G12", None))
        dev.shell_timeout.return_value = "new " + line
        with self.assertRaises(DailyQuotaFull):
            sms._check_dispatch(dev, runner, "G12", None)

    def test_earlier_train_moves_only_the_skipped_trip(self):
        dev, runner = Mock(), Mock()
        at = dt.datetime(2026, 12, 22, 18, 10)
        dev.shell_timeout.return_value = "checkTrain:skip later fans trip trainNo=G28"
        with patch.object(sms, "set_clock") as clock, patch.object(sms, "dispatch") as send:
            self.assertFalse(sms._check_dispatch(dev, runner, "G2", at))
            self.assertTrue(sms._check_dispatch(dev, runner, "G28", at))
            clock.assert_called_once_with(dev, runner, at - dt.timedelta(minutes=1))
            send.assert_called_once_with(dev, runner, "TIME_TICK")

    def test_no_retry_cap_and_explicit_date_follows_device(self):
        day = dt.date(2026, 12, 22)
        start = day
        sid = "train_first_show"
        session = context.Session("train-test")
        dev = Mock()

        def advance(*args, **kwargs):
            nonlocal day
            day += dt.timedelta(days=1)
            return True

        def counter(_dev):
            if (day - start).days < 8:
                return int(dt.datetime.combine(day, dt.time(9), dt.timezone.utc).timestamp()*1000), 2
            return None

        with ExitStack() as stack:
            def mock(obj, attr, **kwargs):
                return stack.enter_context(patch.object(obj, attr, **kwargs))
            mock(runner, "_session", return_value=session)
            mock(runner, "_peek_session", return_value=None)
            mock(runner, "get_device", return_value=dev)
            mock(runner, "_pause_sec")
            mock(runner.app_log, "event")
            mock(runner.fast_clock, "device_timezone", return_value=dt.timezone.utc)
            mock(runner.fast_clock, "read_auto_time", return_value="1")
            mock(runner.scenario_birthday, "device_date", side_effect=lambda d: day)
            mock(train_quota, "device_date", side_effect=lambda d: day)
            mock(train_quota, "read_counter", side_effect=counter)
            mock(runner.freq_control, "advance", side_effect=advance)
            mock(runner.freq_control, "apply_clear")
            stack.enter_context(patch("app.devices.sms_mock.require_root"))
            run = mock(registry.SCENARIOS_BY_ID[sid]["module"], "run",
                       side_effect=[DailyQuotaFull("下发满额"), {"ok": True}])
            runner._run_scenario(session.serial, sid, {"travel_date": start.isoformat(), "mode": "real"})
            self.assertIsNone(session.run["error"])
            self.assertEqual(session.run["result"]["shifted"], 9)
            self.assertEqual(run.call_args.kwargs["travel_date"], (start + dt.timedelta(days=9)).isoformat())
            self.assertEqual(run.call_count, 2)
