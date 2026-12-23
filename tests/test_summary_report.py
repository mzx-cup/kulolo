"""体验报告卡片：合规候选日期与自动切换日期的离线验证。"""
import datetime as dt
import threading
import unittest
from unittest.mock import patch

import app.scenarios.scenario_summary_report as sr
from app.devices.phone_ctl import UiError


class _FakeDev:
    serial = "offline-summary"

    def __init__(self):
        self.stayon_calls = []
        self.key_calls = []
        self.shell_calls = []

    def key(self, code):
        self.key_calls.append(code)

    def stayon(self, on):
        self.stayon_calls.append(bool(on))

    def shell(self, cmd):
        self.shell_calls.append(cmd)
        if "date '+%Y-%m-%d %H:%M:%S'" in cmd:
            return "2027-02-08 09:03:10\n"
        return ""


class _FakeRunner:
    def __init__(self, confirm_results, *args, **kwargs):
        self._confirm = list(confirm_results)
        self._no = 0
        self.confirm_calls = 0

    def check(self):
        pass

    def step(self, title=""):
        self._no += 1

    def ok(self, detail=""):
        pass

    def log(self, msg=""):
        pass

    def shot(self, tag=""):
        pass

    def tick(self, remain):
        pass

    def confirm(self):
        self.confirm_calls += 1
        return self._confirm.pop(0) if self._confirm else False


class SummaryCandidateTests(unittest.TestCase):
    def assert_monthly_shape(self, dates, now):
        self.assertEqual(len(dates), sr.MAX_DATE_ATTEMPTS)
        self.assertEqual(dates, sorted(set(dates)))
        for value in dates:
            self.assertEqual(value.weekday(), 0)
            self.assertTrue(8 <= value.day <= 14)
            self.assertGreater(value, now)
        self.assertGreaterEqual((dates[0] - now).days, sr.MONTHLY_MIN_DAYS_AHEAD)

    def test_monthly_candidates_are_second_mondays_with_network_grace(self):
        cases = [
            (dt.date(2026, 11, 4), dt.date(2026, 12, 14)),
            (dt.date(2026, 12, 1), dt.date(2027, 1, 11)),
            (dt.date(2026, 12, 25), dt.date(2027, 2, 8)),
            (dt.date(2027, 12, 15), dt.date(2028, 2, 14)),
        ]
        for now, expected_first in cases:
            with self.subTest(now=now):
                dates = sr._monthly_candidate_dates(now)
                self.assert_monthly_shape(dates, now)
                self.assertEqual(dates[0], expected_first)

    def test_monthly_candidates_cross_year_forward_only(self):
        dates = sr._monthly_candidate_dates(dt.date(2026, 12, 25), limit=4)
        self.assertEqual(dates, [
            dt.date(2027, 2, 8), dt.date(2027, 3, 8),
            dt.date(2027, 4, 12), dt.date(2027, 5, 10),
        ])
        self.assertTrue(all(d.weekday() == 0 for d in dates))

    def test_original_next_month_example_remains(self):
        self.assertEqual(sr._next_month_second_monday(dt.date(2026, 11, 4)),
                         dt.date(2026, 12, 14))

    def test_yearly_candidates_use_next_available_dec25(self):
        expected = [dt.date(year, 12, 25) for year in range(2026, 2034)]
        self.assertEqual(sr._yearly_candidate_dates(dt.date(2026, 12, 25)), expected)
        self.assertEqual(sr._yearly_candidate_dates(dt.date(2026, 12, 26)),
                         [dt.date(year, 12, 25) for year in range(2027, 2035)])

    def test_candidate_pool_expands_beyond_three_with_time_budget(self):
        self.assertEqual(sr.MAX_DATE_ATTEMPTS, 8)
        self.assertEqual(sr.RETRY_TIME_BUDGET_SEC, 33 * 60)
        self.assertTrue(sr._can_start_another_attempt(1590, 90))
        self.assertFalse(sr._can_start_another_attempt(1591, 90))
        self.assertTrue(sr._can_start_another_attempt(1500, 180))
        self.assertFalse(sr._can_start_another_attempt(1501, 180))


class SummaryRolloverTests(unittest.TestCase):
    def _run(self, report_type, now, confirm_results, *, monotonic_values=None):
        holder = {}

        def make_runner(*args, **kwargs):
            runner = _FakeRunner(confirm_results, *args, **kwargs)
            holder["runner"] = runner
            return runner

        dev = _FakeDev()
        patches = [
            patch.object(sr, "_prepare"),
            patch.object(sr, "device_date", return_value=now),
            patch.object(sr, "restart_brain"),
            patch.object(sr, "set_system_datetime"),
            patch.object(sr, "_wait_screen_on", return_value=True),
            patch.object(sr, "_unlock_with_retries"),
            patch.object(sr, "ensure_home_before_confirm"),
            patch.object(sr.card_inject, "init_rules", return_value=""),
            patch.object(sr.time, "sleep"),
            patch.object(sr, "Runner", side_effect=make_runner),
        ]
        if monotonic_values is not None:
            patches.append(patch.object(sr.time, "monotonic", side_effect=monotonic_values))
        started = [p.start() for p in patches]
        try:
            out = sr.run(dev=dev, report_type=report_type, wait_sec=30,
                         control={"stop": False, "paused": False})
        finally:
            for p in reversed(patches):
                p.stop()
        return out, dev, started, holder

    def test_monthly_second_date_runs_after_first_miss(self):
        now = dt.date(2026, 12, 25)
        out, dev, started, holder = self._run("monthly", now, [False, True])
        restart, setter, _unlock = started[2], started[3], started[5]
        expected = sr._monthly_candidate_dates(now)  # 8个：2/8、3/8、4/12……
        self.assertEqual([c.args[2] for c in setter.call_args_list], expected[:2])
        self.assertEqual([c.args[3:5] for c in setter.call_args_list], [(8, 59), (8, 59)])
        self.assertEqual(restart.call_count, 2)
        self.assertEqual(holder["runner"].confirm_calls, 2)
        self.assertEqual(dev.stayon_calls, [True, False, True, False])
        self.assertFalse(any("notifications" in c for c in dev.shell_calls))
        self.assertTrue(out["ok"])
        self.assertEqual(out["attempt"], 2)
        self.assertEqual(out["target_date"], str(expected[1]))
        self.assertEqual(out["attempts"], [
            {"attempt": 1, "target_date": str(expected[0]), "confirmed_ok": False},
            {"attempt": 2, "target_date": str(expected[1]), "confirmed_ok": True},
        ])
        self.assertIn("第 2/8 次候选日期", out["summary"])

    def test_yearly_second_date_runs_after_first_miss(self):
        now = dt.date(2026, 12, 25)
        out, dev, started, holder = self._run("yearly", now, [False, True])
        setter = started[3]
        self.assertEqual([c.args[2] for c in setter.call_args_list],
                         [dt.date(2026, 12, 25), dt.date(2027, 12, 25)])
        self.assertEqual(holder["runner"].confirm_calls, 2)
        self.assertEqual(dev.stayon_calls, [True, False, True, False])
        self.assertTrue(out["ok"])
        self.assertEqual(out["attempt"], 2)
        self.assertEqual([x["target_date"] for x in out["attempts"]],
                         ["2026-12-25", "2027-12-25"])

    def test_retry_continues_past_three_to_later_years(self):
        out, dev, started, holder = self._run("yearly", dt.date(2026, 12, 25),
                                              [False] * 5 + [True])
        self.assertTrue(out["ok"])
        self.assertEqual(out["attempt"], 6)
        self.assertEqual(out["target_date"], "2031-12-25")
        self.assertEqual(holder["runner"].confirm_calls, 6)
        self.assertEqual(len(started[3].call_args_list), 6)
        self.assertEqual([a["confirmed_ok"] for a in out["attempts"]],
                         [False, False, False, False, False, True])
        self.assertEqual(dev.stayon_calls, [True, False] * 6)

    def test_failed_date_stops_retry_before_watchdog_budget(self):
        with self.assertRaises(UiError) as ctx:
            self._run("yearly", dt.date(2026, 12, 25), [False] * 8,
                      monotonic_values=[0.0, 1700.0])
        message = str(ctx.exception)
        self.assertIn("1 个合规日期", message)
        self.assertIn("时间预算", message)
        self.assertIn("2026-12-25", message)
        self.assertNotIn("2027-12-25", message)

    def test_all_date_candidates_fail_reports_every_tried_date(self):
        now = dt.date(2026, 12, 25)
        with self.assertRaises(UiError) as ctx:
            self._run("yearly", now, [False] * sr.MAX_DATE_ATTEMPTS)
        self.assertIn("8 个合规日期", str(ctx.exception))
        self.assertIn("2026-12-25", str(ctx.exception))
        self.assertIn("2027-12-25", str(ctx.exception))
        self.assertIn("2028-12-25", str(ctx.exception))
        self.assertIn("2033-12-25", str(ctx.exception))

    def test_first_attempt_hit_does_not_open_notification_shade(self):
        out, dev, started, holder = self._run("yearly", dt.date(2026, 12, 25), [True])
        self.assertTrue(out["ok"])
        self.assertEqual(out["attempt"], 1)
        self.assertFalse(any("expand-notifications" in c or "collapse" in c
                             for c in dev.shell_calls))
        self.assertEqual(dev.stayon_calls, [True, False])

    def test_wait_hit_art_is_bounded_and_observes_completion(self):
        started, release = threading.Event(), threading.Event()
        def artwork():
            started.set()
            release.wait(2)
        worker = threading.Thread(target=artwork, daemon=True)
        runner = _FakeRunner([])
        runner._hit_art_thread = worker
        worker.start()
        self.assertTrue(started.wait(1))
        timer = threading.Timer(0.15, release.set)
        timer.start()
        try:
            self.assertTrue(sr._wait_hit_art(runner, timeout=2))
        finally:
            timer.cancel()
            release.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_wait_hit_art_reports_stuck_worker_without_unbounded_wait(self):
        release = threading.Event()
        worker = threading.Thread(target=release.wait, args=(2,), daemon=True)
        runner = _FakeRunner([])
        runner._hit_art_thread = worker
        worker.start()
        try:
            self.assertFalse(sr._wait_hit_art(runner, timeout=0.05))
            self.assertTrue(worker.is_alive())
        finally:
            release.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
