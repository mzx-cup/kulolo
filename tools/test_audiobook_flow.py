"""听书回归：已出卡不跳时；日志不能借其它规则误判成功。"""
import unittest
from unittest.mock import Mock, patch

import card_probe
import scenario_life_card as life


class AudiobookFlowTests(unittest.TestCase):
    def test_existing_card_never_changes_time_or_sends_event(self):
        dev = Mock()
        found = card_probe.CardHit("home", "最近订阅", "最近订阅")
        with patch.object(life, "prepare_test_cloud"), patch.object(life, "_prepare"), \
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
        with patch.object(life, "prepare_test_cloud"), patch.object(life, "_prepare"), \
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
