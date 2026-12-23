"""通勤时间调度：工作日、跨窗口、跨周末与包名隔离。"""
import datetime as dt
import unittest
from unittest.mock import Mock, patch

import app.cards.card_probe as card_probe
import app.scenarios.scenario_life_card as life
from app.devices.phone_ctl import UiError


class CommuteScheduleTests(unittest.TestCase):
    def test_windows_and_weekend_are_forward_only(self):
        cases = {
            "2026-12-04 06:59:00": "2026-12-04 07:00:00",
            "2026-12-04 09:59:00": "2026-12-04 09:59:00",
            "2026-12-04 10:00:00": "2026-12-04 17:00:00",
            "2026-12-04 18:59:00": "2026-12-04 18:59:00",
            "2026-12-04 19:00:00": "2026-12-07 07:00:00",
            "2026-12-05 08:00:00": "2026-12-07 07:00:00",
            "2026-12-06 18:00:00": "2026-12-07 07:00:00",
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                actual = life.next_commute_time(dt.datetime.fromisoformat(source))
                self.assertEqual(str(actual), expected)

    def test_interval_never_moves_back_to_morning_or_into_weekend(self):
        for key in life.COMMUTE_CARDS:
            for shown, expected in (("2026-12-04 09_30_00", (dt.date(2026, 12, 4), 17, 0)),
                                    ("2026-12-04 18_00_00", (dt.date(2026, 12, 7), 7, 0))):
                with self.subTest(card=key, shown=shown), \
                        patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-04 09:00:00"), \
                        patch.object(life, "set_system_datetime") as setter:
                    life._bump_clock_for_interval(Mock(), Mock(), life.CARDS[key],
                                                  {"min_interval": shown, "min_interval_need": 7200})
                    self.assertEqual(setter.call_args.args[2:], expected)

    def test_full_friday_quota_advances_to_monday(self):
        for key in life.COMMUTE_CARDS:
            with patch.object(life, "set_system_datetime") as setter:
                life._jump_next_day(Mock(), Mock(), life.CARDS[key], dt.date(2026, 12, 4), 7, 30)
                self.assertEqual(setter.call_args.args[2:], (dt.date(2026, 12, 7), 7, 30))

    def test_time_change_must_succeed_before_event_dispatch(self):
        dev = Mock()
        with patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-05 08:00:00"), \
                patch.object(life.fast_clock, "set_datetime", return_value=False), \
                patch.object(life, "_dispatch") as dispatch:
            with self.assertRaisesRegex(UiError, "停止投递"):
                life._fire_probe(dev, "com.autonavi.minimap", "10057")
            dispatch.assert_not_called()

    def test_stale_card_outside_window_is_not_success(self):
        with patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-05 08:00:00"), \
                patch.object(life.card_probe, "find_card_fast") as find:
            self.assertIsNone(life._card_visible(Mock(), "navi", life.CARDS["navi"], Mock()))
            find.assert_not_called()

    def test_all_commute_cards_accept_generic_launcher_card_as_candidate(self):
        found = card_probe.CardHit("home", "回家", "回家", texts=["回家", "去公司"],
                                   box=(0, 0, 100, 100))
        with patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-04 08:00:00"), \
                patch.object(life.card_probe, "find_card_fast", return_value=found):
            for key in life.COMMUTE_CARDS:
                with self.subTest(card=key):
                    self.assertIs(life._card_visible(Mock(), key, life.CARDS[key], Mock()), found)

    def test_other_map_brand_is_rejected_for_each_commute_card(self):
        brands = {"navi": "百度地图", "tencent_navi": "高德地图",
                  "baidu_navi": "腾讯地图"}
        with patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-04 08:00:00"):
            for key, brand in brands.items():
                found = card_probe.CardHit("home", "回家", "回家",
                                           texts=["回家", brand], box=(0, 0, 100, 100))
                with self.subTest(card=key), \
                        patch.object(life.card_probe, "find_card_fast", return_value=found):
                    self.assertIsNone(life._card_visible(Mock(), key, life.CARDS[key], Mock()))

    def test_commute_cards_never_enter_click_target_path(self):
        self.assertTrue(life.COMMUTE_CARDS.isdisjoint(life.CLICK_TARGET_CARDS))

    def test_commute_intent_definition_rejection_has_specific_error(self):
        for key in life.COMMUTE_CARDS:
            with self.subTest(card=key):
                dev = Mock()
                dev.shell_timeout.return_value = (
                    "I/TACS-ServiceDispatchManager: handleCreateOrUpdateIntent: "
                    f"filter by intentDefinition, intentId={life.COMMUTE_INTENTS[key]}"
                )
                failure = life._commute_renderer_failure(dev, key, life.CARDS[key])
                self.assertIsInstance(failure, UiError)
                self.assertIn("缺少", str(failure))
                self.assertIn("频控", str(failure))


if __name__ == "__main__":
    unittest.main()
