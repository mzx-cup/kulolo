from datetime import date
import unittest
from unittest.mock import Mock, patch

from app.runtime import context, registry, runner
import app.scenarios.scenario_suggestion_171 as cards
from app.devices.phone_ctl import DailyQuotaFull, UiError


class SuggestionTest(unittest.TestCase):
    def test_catalog(self):
        catalog = {s["id"]: s for s in context._scenarios_json()}
        for sid in cards.IDS:
            self.assertEqual(catalog[sid]["env"], "test")
            self.assertIsNone(runner.freq_control.freq_of(sid))
            self.assertFalse({"trigger_no", "auto_retry"} & {p["key"] for p in catalog[sid]["params"]})
        self.assertEqual(len(cards.NUMBER), 11)

    def test_dynamic_theme_title_requires_matching_widget(self):
        match = runner.card_probe._match_home
        keys = registry.SCENARIOS_BY_ID[cards.THEME_ID]["card_keywords"]
        box = (100, 100, 200, 200)
        node = Mock(rid="com.transsion.theme:id/smart_suggestion_root", center=(140, 160))
        self.assertEqual(match([node], box, ["主题", "小组件"], keys)[1], node.rid)
        node.center = (30, 140)
        self.assertIsNone(match([node], box, ["主题", "小组件"], keys))
        self.assertEqual(match([], box, ["重新发送"], "重新发送"), ("重新发送", "重新发送"))

    def test_preconditions(self):
        dev = Mock()
        for version, sim in [("hios17.10.0", "READY"), ("xos17.0", "LOADED"),
                             ("hios17.1.0", "ABSENT,ABSENT"), ("17.1", "")]:
            dev.shell.side_effect = [version, sim]
            with self.assertRaises(UiError):
                cards.check_device(dev)
        dev.shell.side_effect = ["xos17.1.0", "ABSENT,LOADED"]
        cards.check_device(dev)

    def test_sms_settings_independent_defaults(self):
        params = {"sms_phone": "00000000002", "sms_body": "测试 171!"}
        self.assertEqual(context._allowed_params(registry.SCENARIOS_BY_ID[cards.SMS_ID], params), params)
        with patch.object(cards.time, "time_ns", return_value=123):
            self.assertEqual(cards._sms_values("", ""), (cards.NUMBER, "Test171123"))
            self.assertEqual(cards._sms_values("00000000002", " "), ("00000000002", "Test171123"))
            self.assertEqual(cards._sms_values("", "测试 171!"), (cards.NUMBER, "测试 171!"))
        with self.assertRaises(UiError):
            cards._sms_values("12345; echo", "")

    def test_sms_preserves_draft(self):
        dev = Mock()
        dev.shell.return_value = "disabled"
        dev.shell_timeout.return_value = "disabled"
        dev.find.side_effect = [Mock(text=cards.NUMBER), Mock(text="旧草稿", attrs={})]
        with self.assertRaisesRegex(UiError, "草稿"):
            cards._sms(dev, Mock())
        dev.tap_node.assert_not_called()

    def test_sms_does_not_tap_send_with_radio_on(self):
        dev = Mock()
        dev.shell.return_value = "disabled"
        dev.shell_timeout.return_value = "disabled"
        dev.find.side_effect = [Mock(text=cards.NUMBER), Mock(text=""), Mock(text=cards.NUMBER),
                                Mock(text="Test171123")]
        with patch.object(cards.time, "time_ns", return_value=123):
            with self.assertRaisesRegex(UiError, "蜂窝"):
                cards._sms(dev, Mock())
        dev.tap_node.assert_not_called()
        dev.shell_timeout.assert_any_call("cmd connectivity airplane-mode disable")

    def test_theme_provider_already_installed_works_offline(self):
        dev = Mock()
        dev.shell.return_value = "[com.transsion.theme.smartsuggestion]"
        with patch.object(cards.shutil, "copyfile") as copy:
            cards._ensure_theme_provider(dev, Mock())
            copy.assert_not_called()

    def test_missing_provider_upgrades_and_rechecks(self):
        dev = Mock()
        dev.shell.side_effect = ["", "[com.transsion.theme.smartsuggestion]"]
        with patch.object(cards.shutil, "copyfile"), \
             patch.object(cards.apk_share, "package_of", return_value=cards.THEME), \
             patch.object(cards, "_adb", return_value=(0, "Success")) as install:
            cards._ensure_theme_provider(dev, Mock())
            self.assertEqual(install.call_args.args[1:3], ("install", "-r"))
            self.assertEqual(dev.shell.call_count, 2)

    def test_debug_error_names_contact(self):
        dev = Mock()
        dev.shell.return_value = "package:/theme.apk"
        with patch.object(cards, "_prepare", return_value=(1080, 2364)), \
             patch.object(cards, "_open_panel", side_effect=UiError("no access")):
            with self.assertRaisesRegex(UiError, "吕晓燕.*IMEI"):
                cards._test_theme(dev, Mock())

    def test_daily_retry_beyond_three_days(self):
        session = context.Session("unit-theme")
        session.dev = Mock()
        sid = cards.THEME_ID
        module = registry.SCENARIOS_BY_ID[sid]["module"]
        with patch.object(runner, "_session", return_value=session), \
             patch.object(runner, "_peek_session", return_value=session), \
             patch.object(runner, "get_device", return_value=session.dev), \
             patch.object(runner, "_pause_sec"), patch.object(cards, "check_device"), \
             patch.object(module, "run", side_effect=[DailyQuotaFull("quota")] * 5 + [{"ok": True}]) as run, \
             patch.object(runner.freq_control, "advance", return_value=True) as advance, \
             patch.object(runner.fast_clock, "restore_auto_time"), \
             patch.object(runner.fast_clock, "read_clock_text", return_value=""), \
             patch.object(runner.scenario_power_outage, "restore_region_after_run"), \
             patch.object(runner, "_restore_locale_after_run"), patch.object(runner.run_history, "record_run"):
            runner._run_scenario("unit-theme", sid, {})
        self.assertEqual(run.call_count, 6)
        self.assertEqual([c.args[1:] for c in advance.call_args_list], [("day", 1)] * 5)

    def test_theme_detects_only_current_unlock_quota(self):
        dev = Mock()
        old = "10:33:05 TAB.RuleManager: isRuleMatch AND not match:sb=2,22, ruleId=10115"
        fresh = old.replace("05 ", "08 ")
        with patch.object(cards, "device_date", return_value=date(2026, 12, 23)), \
             patch.object(cards, "set_system_datetime") as clock, \
             patch.object(cards, "_wait_screen_on", return_value=True), \
             patch.object(cards, "_fast_unlock"), patch.object(cards.time, "sleep"):
            dev.shell.side_effect = [old, old + "\n" + fresh]
            runner = Mock()
            cards._theme(dev, runner)
            self.assertTrue(runner.theme_full)
            self.assertEqual(clock.call_args.args[2], date(2026, 12, 23))
            dev.shell.side_effect = [old, old + "\nsendIntent: theme provider status=loading"]
            cards._theme(dev, runner)
            self.assertFalse(runner.theme_full)
            self.assertEqual(clock.call_args.args[2], date(2026, 12, 23))
