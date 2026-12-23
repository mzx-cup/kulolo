import datetime as dt
import unittest
from unittest.mock import Mock, patch

import app.scenarios.scenario_transsion_work as work


class WorkTests(unittest.TestCase):
    def test_next_workday(self):
        for day in (18, 19, 20):
            now = dt.datetime(2026, 12, day, 14)
            self.assertEqual(work.next_slot(now, 9, 50), dt.datetime(2026, 12, 21, 9, 50))

    def test_afternoon_same_day(self):
        now = dt.datetime(2026, 12, 21, 10)
        self.assertEqual(work.next_slot(now, 13, 30), now.replace(hour=13, minute=30))

    def test_invalid_slot(self):
        with self.assertRaises(work.UiError):
            work.run(Mock(), slot="09:00")

    def usage_device(self, weekly_ms):
        dev = Mock()
        dev.focus.return_value = "com.transsion.launcher3/Home"
        dev.shell.return_value = f"""1797907334
user=0
  In-memory daily stats
  beginTime=1797871695294 endTime=1797907325824
    package={work.PACKAGE} totalTimeUsed=171004
  In-memory weekly stats
  beginTime=1797905355639 endTime=1797907325824
    package={work.PACKAGE} totalTimeUsed={weekly_ms}
  In-memory monthly stats
  beginTime=1795905355639 endTime=1797907325824
    package={work.PACKAGE} totalTimeUsed=999999
user=10
  In-memory weekly stats
  beginTime=1797905355639 endTime=1797907325824
    package={work.PACKAGE} totalTimeUsed=9999999"""
        return dev

    def test_0867_usage_and_threshold(self):
        for used in (779087, 300000):
            dev = self.usage_device(used)
            self.assertEqual(work.usage_ms(dev), used)
            dev.shell.reset_mock()
            work.foreground(dev, Mock())
            dev.shell.assert_called_once()
            dev.wait_focus.assert_not_called()

    def test_only_wait_remaining_seconds(self):
        dev, runner = self.usage_device(291500), Mock()
        with patch.object(work, "time") as timer:
            timer.monotonic.side_effect = [0, 8, 9]
            work.foreground(dev, runner)
            runner.tick.assert_called_once()
            dev.key.assert_called_once_with(work.KEY_HOME)

    def test_unknown_usage_never_starts_full_wait(self):
        dev = self.usage_device(0)
        dev.shell.return_value = "Permission Denial"
        with self.assertRaises(work.UiError):
            work.foreground(dev, Mock())
        dev.wait_focus.assert_not_called()

    def test_screen_off(self):
        dev = self.usage_device(220000)
        dev.screen_on.return_value = False
        with self.assertRaises(work.UiError):
            work.foreground(dev, Mock())

    @patch.object(work.fast_clock, "set_datetime", return_value=True)
    @patch.object(work.life, "_dispatch")
    @patch.object(work.card_probe, "find_card_fast")
    def test_visible_card_wins_over_background_denial_or_missing_logs(self, find, send, clock):
        for outcome in ("Error: app is in background", "Starting service", work.UiError("未启动")):
            dev, runner = Mock(), Mock()
            dev.shell.side_effect = ["2026-12-21 08:00:00", "2026-12-21 09:50"]
            send.side_effect = [outcome]
            self.assertTrue(work.trigger(dev, runner, 9, 50)["ok"])
            self.assertIs(runner.pre_hit, find.return_value)
            runner.confirm.assert_called_once()
            clock.assert_called_with(dev, dt.date(2026, 12, 21), 9, 49, second=45, pulse=False)
            send.assert_called_with(dev, "AppSuggestEvent", {"app_list": [work.PACKAGE]},
                                    foreground_demo_host=True)

    @patch.object(work.fast_clock, "set_datetime", return_value=True)
    @patch.object(work.life, "_dispatch", return_value="Starting service")
    @patch.object(work.card_probe, "find_card_fast", return_value=None)
    def test_dispatch_alone_is_not_a_hit(self, find, send, clock):
        dev, runner = Mock(), Mock()
        dev.shell.side_effect = ["2026-12-21 08:00:00", "2026-12-21 09:50",
                                 "12-21 09:50:00 parseRuleEntity:sendIntent ruleId=10013"]
        with patch.object(work.time, "sleep"), patch.object(work.card_probe, "find_widget", return_value=None):
            with self.assertRaisesRegex(work.UiError, "智慧建议小部件"):
                work.trigger(dev, runner, 9, 50)
        runner.confirm.assert_not_called()

    @patch.object(work.fast_clock, "set_datetime", return_value=True)
    @patch.object(work.life, "_dispatch", return_value="Starting service")
    @patch.object(work.card_probe, "find_card_fast")
    def test_rescan_same_delivery_before_advancing(self, find, send, clock):
        dev, runner, card = Mock(), Mock(), Mock()
        dev.shell.side_effect = ["2026-12-21 08:00:00", "2026-12-21 09:50",
                                 "12-21 09:50:00 parseRuleEntity:sendIntent ruleId=10013"]
        find.side_effect = [None, card]
        with patch.object(work.time, "sleep"):
            self.assertTrue(work.trigger(dev, runner, 9, 50)["ok"])
        self.assertIs(runner.pre_hit, card)
        self.assertFalse(find.call_args.kwargs["stop_on_repeat"])
        self.assertEqual(dev.restart_launcher.call_count, 2)
        send.assert_called_once()
        clock.assert_called_once()

    @patch.object(work.fast_clock, "set_datetime", return_value=True)
    @patch.object(work.life, "_dispatch", return_value="Starting service")
    @patch.object(work.card_probe, "find_card_fast")
    def test_missed_twice_rolls_friday_to_monday(self, find, send, clock):
        dev, runner, card = Mock(), Mock(), Mock()
        dev.shell.side_effect = ["2026-12-25 08:00:00", "2026-12-25 09:50",
                                 "12-25 09:50:00 parseRuleEntity:sendIntent ruleId=10013",
                                 "2026-12-28 09:50"]
        find.side_effect = [None, None, card]
        with patch.object(work.time, "sleep"), patch.object(work.card_probe, "find_widget"), \
                patch.object(work, "_tacs_definition_present", return_value=True):
            self.assertTrue(work.trigger(dev, runner, 9, 50)["ok"])
        self.assertEqual([c.args[1].day for c in clock.call_args_list], [25, 28])
        runner.confirm.assert_called_once()
        self.assertIs(runner.pre_hit, card)

    def test_alternating_blank_and_explore_does_not_hide_later_card(self):
        probe, dev = work.card_probe, Mock()
        dev.focus.return_value = "com.transsion.launcher3/Home"
        pages = [["探索更多"], [], ["探索更多"], [], ["探索更多"], ["Transsioner日历"]]
        with patch.object(probe, "island_expanded", return_value=False), \
                patch.object(probe, "find_widget", return_value=(0, 0, 400, 400)), \
                patch.object(probe, "in_app_drawer", return_value=False), \
                patch.object(probe, "card_area_texts", side_effect=pages), \
                patch.object(probe, "card_box"), patch.object(work.time, "sleep"):
            hit = work._rescan_work_card(dev, Mock())
        self.assertEqual(hit.index, 5)
        self.assertEqual(hit.text, "Transsioner日历")

    @patch.object(work.fast_clock, "set_datetime", return_value=True)
    @patch.object(work.life, "_dispatch", return_value="Starting service")
    @patch.object(work.card_probe, "find_card_fast")
    def test_quota_retry_does_not_repeat_foreground(self, find, send, clock):
        dev, runner = Mock(), Mock()
        replies = ["2026-12-23 08:00:00"]
        for day, reason in ((23, "13,22"), (24, "13,22"), (25, "13,22"), (28, "13,22,14,16")):
            replies.extend([f"2026-12-{day} 09:50",
                            f"12-{day} 09:50:00.543 TAB.RuleManager: isRuleMatch AND not match:sb={reason}, ruleId=10013"])
        dev.shell.side_effect = replies + ["2026-12-29 09:50"]
        find.side_effect = [None] * 4 + [Mock()]
        reset = Mock()
        with patch.object(work, "foreground") as foreground:
            self.assertTrue(work.trigger(dev, runner, 9, 50, reset_watchdog=reset)["ok"])
            foreground.assert_not_called()
        self.assertEqual(reset.call_count, 4)
        self.assertEqual([call.args[1].day for call in clock.call_args_list], [23, 24, 25, 28, 29])

    @patch.object(work, "_try_slot")
    def test_keeps_advancing_without_recursion(self, attempt):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "2026-12-25 11:00:00"
        attempt.side_effect = ["额度已满"] * 1200 + [None]
        self.assertTrue(work.trigger(dev, runner, 13, 30)["ok"])
        slots = [call.args[2] for call in attempt.call_args_list]
        self.assertEqual(len(set(slots)), 1201)
        self.assertEqual(slots[1], dt.datetime(2026, 12, 28, 13, 30))
        self.assertTrue(all(s.weekday() < 5 and s.time() == dt.time(13, 30) for s in slots))

    @patch.object(work, "_try_slot", return_value="额度已满")
    def test_stop_prevents_another_clock_change(self, attempt):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "2026-12-25 09:00:00"
        runner.check.side_effect = [None, work.UiError("用户结束场景")]
        with self.assertRaisesRegex(work.UiError, "用户结束"):
            work.trigger(dev, runner, 9, 50)
        attempt.assert_called_once()
