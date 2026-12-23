"""听书回归：已出卡不跳时；日志不能借其它规则误判成功。"""
import unittest
from unittest.mock import Mock, patch

import app.cards.card_probe as card_probe
import app.scenarios.scenario_life_card as life


class AudiobookFlowTests(unittest.TestCase):
    def test_english_widget_text(self):
        keywords = life.CARD_KEYWORDS["audiobook"]
        for text in ("Recently Subscribed", "DISCOVER\nALBUMS", "No subscribed albums yet",
                     "You haven't subscribed to any albums yet", "Explore Albums",
                     "Continue Listening", "Resume listening", "Ximalaya Audiobooks"):
            with self.subTest(text=text):
                self.assertIsNotNone(card_probe.match_any([text], keywords))
        self.assertIsNone(card_probe.match_any(["AI Suggestions", "Play music"], keywords))

    def test_six_cooldowns_do_not_consume_retry_budget(self):
        dev = Mock()
        dev.screenshot_png.return_value = b"test screenshot"
        found = card_probe.CardHit("home", "Explore Albums", "Explore albums")
        probes = [dict(matched=False, blocked="21", country="CN", usage=1900000,
                       min_interval=f"2027-01-01 {hour:02d}_00_00", min_interval_need=7200)
                  for hour in range(6, 18, 2)]
        clocks = ["2027-01-01 06:01:00"]
        for hour in range(6, 18, 2):
            clocks.extend([f"2027-01-01 {hour:02d}:03:00"] * 2)
        clocks.append("2027-01-01 18:02:00")
        with patch.object(life, "prepare_prod_cloud"), patch.object(life, "_prepare"), \
                patch.object(life, "_card_visible", side_effect=[None] * 12 + [found]), \
                patch.object(life, "_ensure_installed", return_value=life.CARDS["audiobook"]["app"]), \
                patch.object(life, "ensure_country_cn"), patch.object(life.time, "sleep"), \
                patch.object(life.fast_clock, "read_clock_text", side_effect=clocks), \
                patch.object(life, "_fire_probe", side_effect=probes), \
                patch.object(life, "set_system_datetime") as clock, \
                patch.object(life, "ensure_home_before_confirm"):
            result = life.run(dev, card="audiobook", confirm_fn=lambda r: True)
        self.assertTrue(result["ok"])
        self.assertEqual([call.args[3:] for call in clock.call_args_list],
                         [(hour, 2) for hour in range(8, 20, 2)])

    def test_existing_card_never_changes_time_or_sends_event(self):
        dev = Mock()
        found = card_probe.CardHit("home", "最近订阅", "最近订阅")
        with patch.object(life, "prepare_prod_cloud"), patch.object(life, "_prepare"), \
                patch.object(life, "_card_visible", return_value=found), \
                patch.object(life, "set_system_datetime") as clock, \
                patch.object(life, "_fire_probe") as fire, \
                patch.object(life, "ensure_country_cn") as country:
            result = life.run(dev, card="audiobook", confirm_fn=lambda r: True)
        self.assertTrue(result["existing_card"])
        clock.assert_not_called()
        fire.assert_not_called()
        country.assert_not_called()

    def test_card_appearing_after_event_wins_over_frequency_rejection(self):
        dev = Mock()
        dev.screenshot_png.return_value = b"test screenshot"
        found = card_probe.CardHit("home", "最近订阅", "最近订阅")
        probe = {"matched": False, "blocked": "21", "country": "CN", "usage": 1900000}
        with patch.object(life, "prepare_prod_cloud"), patch.object(life, "_prepare"), \
                patch.object(life, "_card_visible", side_effect=[None, found]), \
                patch.object(life, "_ensure_installed", return_value="com.ximalaya.ting.android"), \
                patch.object(life, "ensure_country_cn"), \
                patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-03 10:30:00"), \
                patch.object(life.time, "sleep"), \
                patch.object(life, "_fire_probe", return_value=probe) as fire, \
                patch.object(life, "set_system_datetime") as clock, \
                patch.object(life, "_handle_blocker") as remedy, \
                patch.object(life, "ensure_home_before_confirm"):
            result = life.run(dev, card="audiobook", confirm_fn=lambda r: True)
        self.assertTrue(result["ok"])
        fire.assert_called_once()
        clock.assert_not_called()
        remedy.assert_not_called()

    def test_six_full_days_do_not_consume_retry_budget(self):
        dev = Mock()
        dev.screenshot_png.return_value = b"test screenshot"
        found = card_probe.CardHit("home", "最近订阅", "最近订阅")
        probe = {"matched": False, "blocked": "22", "day_counts": [("2", "2")], "country": "CN", "usage": 1900000}
        with patch.object(life, "prepare_prod_cloud"), patch.object(life, "_prepare"), \
                patch.object(life, "_card_visible", side_effect=[None] * 13 + [found]), \
                patch.object(life, "_ensure_installed", return_value="com.ximalaya.ting.android"), \
                patch.object(life, "ensure_country_cn"), \
                patch.object(life.fast_clock, "read_clock_text", side_effect=[
                    f"2026-12-{day:02d} 10:30:00" for day in [3, 3, 4, 5, 6, 7, 8, 9, 9]]), \
                patch.object(life.time, "sleep"), \
                patch.object(life, "_fire_probe", return_value=probe) as fire, \
                patch.object(life, "set_system_datetime") as clock, \
                patch.object(life, "ensure_home_before_confirm"):
            result = life.run(dev, card="audiobook", confirm_fn=lambda r: True)
        self.assertTrue(result["ok"])
        self.assertEqual(fire.call_count, 7)
        self.assertEqual([call.args[2].day for call in clock.call_args_list], list(range(4, 10)))

    def test_tcs_filter_for_audiobook(self):
        dev = Mock()
        dev.shell_timeout.return_value = ("filter by intentDefinition, intentId="
                                          "transsion.intent.aitips.AITIPS_Ximalaya_Audiobook_Widget")
        with self.assertRaisesRegex(life.UiError, "10056.*intentDefinition"):
            life._watch_card(dev, Mock(), "audiobook", life.CARDS["audiobook"])

    @patch.object(life.time, "sleep")
    def test_unrelated_rule_match_does_not_count_as_audiobook_success(self, _sleep):
        dev = Mock()
        logs = ("isRuleMatch AND match:sb=9,13,21,22,\n"
                "isRuleMatch AND not match:sb=9,13,21, ruleId=10056")
        with patch.object(life, "_dispatch", return_value="Starting service: Intent {}"), \
                patch.object(life, "_read_rule_logs", return_value=logs):
            result = life._fire_probe(dev, "com.ximalaya.ting.android", "10056")
        self.assertFalse(result["matched"])
        self.assertEqual(result["blocked"], "21")

    @patch.object(life.time, "sleep")
    def test_rule_scoped_daily_count_is_available_to_retry(self, _sleep):
        dev = Mock()
        logs = ("isRuleSkip:ruleId=10056 key=audiobook value=1\n"
                "DayCountAbility: isAbilityMatch:value=2 count=2\n"
                "isRuleMatch AND not match:sb=9,13,21,22, ruleId=10056\n"
                "isRuleSkip:ruleId=10057 key=navi value=1\n"
                "DayCountAbility: isAbilityMatch:value=1 count=0\n")
        with patch.object(life, "_dispatch", return_value="Starting service: Intent {}"), \
                patch.object(life, "_read_rule_logs", return_value=logs):
            result = life._fire_probe(dev, "com.ximalaya.ting.android", "10056")
        self.assertEqual(result["day_counts"], [("2", "2")])
        self.assertEqual(result["blocked"], "22")


if __name__ == "__main__":
    unittest.main()
