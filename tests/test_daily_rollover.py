import unittest
from unittest.mock import Mock

import app.cards.card_inject as card_inject
import app.cards.freq_control as freq_control


class DailyRolloverTests(unittest.TestCase):
    def test_rule_scope_and_final_blocker(self):
        dev = Mock()
        dev.shell.return_value = "12-28 10:01:00"
        dev.shell_timeout.return_value = (
            "12-28 10:00:00 TAB.RuleManager: isRuleMatch AND not match:sb=9,22, ruleId=10104\n"
            "12-28 10:00:01 TAB.RuleManager: isRuleMatch AND not match:sb=9,22,26, ruleId=10056")
        self.assertEqual(freq_control._recent_rule_blockers(dev, rule_id=10056), ["26"])
        self.assertEqual(freq_control.classify_failure(dev, (), rule_id=10104)[0], "daily_quota")
        self.assertNotEqual(freq_control.classify_failure(dev, ())[0], "daily_quota")

    def test_tacs_limit_must_match_intent_and_period(self):
        dev = Mock()
        dev.shell_timeout.return_value = (
            "filter by limit, intentId=test.extra 2 in day\n"
            "filter by limit, intentId=test 2 in month")
        self.assertFalse(card_inject._daily_rejection(dev, "test"))
        dev.shell_timeout.return_value += "\nfilter by limit, intentId=test 2 in day"
        self.assertTrue(card_inject._daily_rejection(dev, "test"))
