import time
import unittest
from unittest.mock import Mock

import app.cards.freq_control as freq_control
from app.scenarios.scenario_birthday import refresh_important_config, UiError


class ImportantConfigTests(unittest.TestCase):
    def test_all_eight_rules_use_only_their_own_result(self):
        self.assertEqual(set(freq_control.IMPORTANT_RULES.values()), set(range(10045, 10053)))
        for sid, rule in freq_control.IMPORTANT_RULES.items():
            with self.subTest(sid=sid):
                dev = Mock()
                dev.shell.return_value = "12-19 14:11:16"
                dev.shell_timeout.return_value = (
                    f"12-19 14:11:13.378 TAB.RuleManager: isRuleMatch AND not match:sb=2,52,21,36,35, ruleId={rule}\n"
                    "12-19 14:11:14.000 TAB.RuleManager: isRuleMatch AND not match:sb=22, ruleId=10104")
                reason, _ = freq_control.classify_failure(
                    dev, (), morning_texts=["1", "日程", "0", "待办"], rule_id=rule)
                self.assertEqual(reason, "important_mismatch")

    def device(self, count):
        dev = Mock()
        dev.shell.side_effect = ["", str(int(time.time())), "6441", "", "26732"]
        dev.shell_timeout.return_value = (
            "getHolidayCardConfig onSuccess :data=CardInfo{cardsCount=8}\n"
            f"getImportantCardConfig onSuccess :data=CardInfo{{version=20261009112437, cardsCount={count}}}\n"
            "getImportantCardConfig onSuccess :nextRequestTime=1797676838742")
        return dev

    def test_new_process_config(self):
        dev, runner = self.device(5), Mock()
        refresh_important_config(dev, runner)
        self.assertIn("--pid=26732", dev.shell_timeout.call_args.args[0])
        runner.ok.assert_called_once()
        self.assertFalse(any("pm clear" in c.args[0] for c in dev.shell.call_args_list))

    def test_empty_config(self):
        with self.assertRaises(UiError):
            refresh_important_config(self.device(0), Mock())
