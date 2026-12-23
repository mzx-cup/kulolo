"""一键打车/点餐：出卡前的 mock 国家码前置与「已满足不重复写」。"""
import re
import unittest
from unittest.mock import Mock, patch

import app.cards.card_probe as card_probe
import app.scenarios.scenario_app_suggest as app_suggest
import app.scenarios.scenario_life_card as life
from app.devices.phone_ctl import UiError


def _hit():
    return card_probe.CardHit("home", "出行时间", "出行时间", texts=["出行时间", "差不多该出发了"])


class MockCountryTests(unittest.TestCase):
    def test_reads_mock_country_from_prefs(self):
        dev = Mock()
        dev.shell.return_value = ('<string name="KEY_MOCK_COUNTRY_CODE">PK</string>')
        self.assertEqual(life._mock_country_of(dev), "PK")
        dev.shell.assert_called_once()
        self.assertIn("DEV_OPTIONS_PREFS_NAME.xml", dev.shell.call_args.args[0])

    def test_unreadable_prefs_is_empty_not_crash(self):
        dev = Mock()
        dev.shell.side_effect = RuntimeError("run-as failed")
        self.assertEqual(life._mock_country_of(dev), "")

    def test_oobe_already_matching_skips_debug_page(self):
        dev = Mock()
        dev.shell.return_value = "PK"
        r = Mock()
        with patch.object(life, "_mock_country_of") as reader:
            self.assertTrue(life.ensure_mock_country(dev, r, "pk"))
        reader.assert_not_called()
        self.assertNotIn("am force-stop com.transsion.atomicbrain", " ".join(
            str(c) for c in dev.mock_calls))

    def test_missing_country_is_refused(self):
        self.assertFalse(life.ensure_mock_country(Mock(), Mock(), " "))
        self.assertFalse(life.ensure_mock_country(Mock(), Mock(), ""))

    def test_writes_debug_page_then_restarts_brain(self):
        dev = Mock()
        dev.shell.return_value = "NG"
        r = Mock()
        field, save = Mock(), Mock()
        with patch.object(life, "_mock_country_of", return_value=""), \
                patch.object(life.card_inject, "ensure_demo_host"), \
                patch.object(life.time, "sleep"):
            dev.wait_node.side_effect = [field, save]
            with patch("app.scenarios.scenario_power_outage_171._set_field") as set_field:
                self.assertTrue(life.ensure_mock_country(dev, r, "PK"))
        set_field.assert_called_once_with(dev, "et_mock_country", "PK")
        dev.tap_node.assert_called_once_with(save)
        shells = " ".join(str(c) for c in dev.shell.call_args_list)
        self.assertIn("am force-stop com.transsion.atomicbrain", shells)

    def test_existing_mock_value_skips_form_but_still_restarts_brain(self):
        dev = Mock()
        dev.shell.return_value = "NG"
        r = Mock()
        with patch.object(life, "_mock_country_of", return_value="PK"), \
                patch.object(life.time, "sleep"):
            self.assertTrue(life.ensure_mock_country(dev, r, "PK"))
        dev.wait_node.assert_not_called()
        self.assertNotIn("am start", " ".join(str(c) for c in dev.shell.call_args_list))
        self.assertIn("am force-stop com.transsion.atomicbrain",
                      " ".join(str(c) for c in dev.shell.call_args_list))

    def test_missing_debug_page_returns_false_and_no_restart(self):
        dev = Mock()
        dev.shell.return_value = "NG"
        r = Mock()
        with patch.object(life, "_mock_country_of", return_value=""), \
                patch.object(life.card_inject, "ensure_demo_host"), \
                patch.object(life.time, "sleep"):
            dev.wait_node.side_effect = UiError("没等到输入框")
            self.assertFalse(life.ensure_mock_country(dev, r, "PK"))
        self.assertNotIn("am force-stop com.transsion.atomicbrain",
                         " ".join(str(c) for c in dev.shell.call_args_list))

    def test_ensure_country_cn_is_thin_wrapper(self):
        with patch.object(life, "_country_is_cn", return_value=False), \
                patch.object(life, "ensure_mock_country", return_value=True) as mock_country:
            self.assertTrue(life.ensure_country_cn(Mock(), Mock()))
        self.assertEqual(mock_country.call_args.args[2], "CN")
        self.assertFalse(mock_country.call_args.kwargs.get("restart_brain", False))


class RuleSwitchTests(unittest.TestCase):
    def test_switch_already_on_is_left_alone(self):
        dev = Mock()
        dev.shell.return_value = "1"
        r = Mock()
        self.assertTrue(app_suggest.ensure_rule_switch(dev, r, app_suggest.TAXI_PACKAGE))
        shells = " ".join(str(c) for c in dev.shell.call_args_list)
        self.assertIn("settings get global atomic_switch_item_one_click_taxi", shells)
        self.assertNotIn("settings put global", shells)

    def test_switch_off_is_put_back_on(self):
        dev = Mock()
        dev.shell.side_effect = ["0", "", "1"]
        r = Mock()
        self.assertTrue(app_suggest.ensure_rule_switch(dev, r, app_suggest.TAXI_PACKAGE))
        self.assertIn("settings put global atomic_switch_item_one_click_taxi 1",
                      dev.shell.call_args_list[1].args[0])

    def test_switch_write_failure_warns(self):
        dev = Mock()
        dev.shell.side_effect = ["0", "", "0"]
        r = Mock()
        self.assertFalse(app_suggest.ensure_rule_switch(dev, r, app_suggest.TAXI_PACKAGE))
        self.assertTrue(any("写不进去" in str(c) for c in r.log.call_args_list))

    def test_food_uses_order_switch(self):
        dev = Mock()
        dev.shell.return_value = "1"
        app_suggest.ensure_rule_switch(dev, Mock(), app_suggest.FOOD_PACKAGE)
        self.assertIn("atomic_switch_item_one_click_order", dev.shell.call_args_list[0].args[0])

    def test_visha_uses_music_switch(self):
        dev = Mock()
        dev.shell.side_effect = ["0", "", "1"]
        r = Mock()
        self.assertTrue(app_suggest.ensure_rule_switch(dev, r, "com.transsion.magicshow"))
        self.assertIn("settings get global atomic_switch_item_aitips_visha_music",
                      dev.shell.call_args_list[0].args[0])
        self.assertIn("settings put global atomic_switch_item_aitips_visha_music 1",
                      dev.shell.call_args_list[1].args[0])

    def test_unknown_package_skips_switch_check(self):
        dev = Mock()
        self.assertTrue(app_suggest.ensure_rule_switch(dev, Mock(), "com.other.app"))
        dev.shell.assert_not_called()

    def test_dispatch_failure_retries_after_warming_demo_host(self):
        dev = Mock()
        r = Mock()
        bad = "Starting service: Intent\nError: Not found; no service started."
        good = "Starting service: Intent { ... }"
        with patch.object(app_suggest, "dispatch_app_suggest", side_effect=[bad, good]), \
                patch.object(app_suggest.card_inject, "warm_demo_host") as warm, \
                patch.object(app_suggest, "_watch_card", return_value=_hit()), \
                patch.object(app_suggest.time, "sleep"):
            hit = app_suggest._fire_and_watch(dev, r, app_suggest.TAXI_PACKAGE, 10)
        self.assertIsNotNone(hit)
        warm.assert_called_once_with(dev, r, force=True)
        self.assertTrue(any("强制重启 DemoHost" in str(c) for c in r.log.call_args_list))

    def test_dispatch_failure_twice_still_degrades_to_warning(self):
        dev = Mock()
        r = Mock()
        bad = "Error: Not found; no service started."
        with patch.object(app_suggest, "dispatch_app_suggest", return_value=bad), \
                patch.object(app_suggest.card_inject, "warm_demo_host"), \
                patch.object(app_suggest, "_watch_card", return_value=None), \
                patch.object(app_suggest.time, "sleep"):
            hit = app_suggest._fire_and_watch(dev, r, app_suggest.TAXI_PACKAGE, 10)
        self.assertIsNone(hit)
        self.assertTrue(any("投递未成功" in str(c) for c in r.log.call_args_list))


class AppSuggestFlowTests(unittest.TestCase):
    def test_taxi_ensures_pk_before_dispatching_event(self):
        dev = Mock()
        dev.screenshot_png.return_value = b"png"
        order = []
        with patch.object(app_suggest, "_ensure_app"), \
                patch.object(app_suggest, "_prepare"), \
                patch.object(app_suggest, "ensure_mock_country",
                             side_effect=lambda *a, **k: order.append("country") or True) as country, \
                patch.object(app_suggest, "_fire_and_watch",
                             side_effect=lambda *a, **k: order.append("fire") or _hit()), \
                patch.object(app_suggest, "ensure_home_before_confirm"), \
                patch.object(app_suggest.time, "sleep"):
            result = app_suggest.run(dev, app_package=app_suggest.TAXI_PACKAGE,
                                     wait_sec=10, confirm_fn=lambda r: True)
        self.assertEqual(order, ["country", "fire"])
        self.assertEqual(country.call_args.args[2], "PK")
        self.assertTrue(result["mock_country"])
        self.assertTrue(result["ok"])

    def test_food_does_not_touch_mock_country(self):
        dev = Mock()
        dev.screenshot_png.return_value = b"png"
        with patch.object(app_suggest, "_ensure_app"), \
                patch.object(app_suggest, "_prepare"), \
                patch.object(app_suggest, "device_date", return_value=__import__("datetime").date(2026, 12, 16)), \
                patch.object(app_suggest, "set_system_datetime"), \
                patch.object(app_suggest, "ensure_mock_country") as country, \
                patch.object(app_suggest, "_fire_and_watch", return_value=_hit()), \
                patch.object(app_suggest, "ensure_home_before_confirm"), \
                patch.object(app_suggest.time, "sleep"):
            result = app_suggest.run(dev, app_package=app_suggest.FOOD_PACKAGE,
                                     hour=11, minute=30, wait_sec=10,
                                     confirm_fn=lambda r: True)
        country.assert_not_called()
        self.assertFalse(result["mock_country"])

    def test_country_lookup_only_knows_taxi(self):
        self.assertEqual(app_suggest.APP_COUNTRY, {app_suggest.TAXI_PACKAGE: "PK"})


if __name__ == "__main__":
    unittest.main()
