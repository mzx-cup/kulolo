"""媒体卡频控、选包与 Instagram 占位包回归。"""
import datetime as dt
import io
import json
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import scenario_life_card as life


class MediaRuleTests(unittest.TestCase):
    def test_only_requested_cards_require_test_cloud(self):
        self.assertEqual(life.TEST_CLOUD_CARDS, {"navi", "tencent_navi", "baidu_navi", "audiobook", "qqmusic"})

    def test_switch_and_refresh_test_cloud_before_going_home(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = ""
        prior = SimpleNamespace(attrs={"checked": "false"})
        selected = SimpleNamespace(attrs={"checked": "true"})
        config = SimpleNamespace(center=(250, 1800))
        cloud = SimpleNamespace(center=(250, 1940))
        dev.find_opt.side_effect = [prior, config, cloud]
        dev.find.return_value = selected
        with patch.object(life.card_inject, "ensure_demo_host"), \
                patch.object(life, "_prepare", return_value=(1080, 2364)), \
                patch.object(life, "cloud_environment_type", side_effect=[0, 1]), \
                patch.object(life, "_intent_config_replies", side_effect=[set(), {"IntentDefinitionResponse(code=0,"}]), \
                patch.object(life.time, "sleep"):
            life.prepare_test_cloud(dev, runner)
        self.assertEqual([call.args[0] for call in dev.tap_node.call_args_list], [prior, config, cloud])
        dev.key.assert_called_once_with(life.KEY_HOME)

    def test_mismatched_cloud_stops_before_publishing(self):
        dev, runner = Mock(), Mock()
        dev.find_opt.return_value = SimpleNamespace(attrs={"checked": "true"})
        with patch.object(life.card_inject, "ensure_demo_host"), \
                patch.object(life, "_prepare", return_value=(1080, 2364)), \
                patch.object(life, "cloud_environment_type", return_value=0):
            with self.assertRaisesRegex(life.UiError, "停止触发"):
                life.prepare_test_cloud(dev, runner)
        dev.tap_node.assert_not_called()
        dev.key.assert_not_called()

    def test_music_video_windows_do_not_move_backwards(self):
        for key in ("music", "video"):
            for source, expected in (("2026-12-05 09:30:00", "2026-12-05 10:00:00"),
                                     ("2026-12-05 15:00:00", "2026-12-05 15:00:00"),
                                     ("2026-12-05 22:00:00", "2026-12-06 10:00:00")):
                self.assertEqual(str(life.next_available_time(life.CARDS[key], dt.datetime.fromisoformat(source))), expected)

    def test_two_hour_cooldown_past_closing_time_uses_next_day(self):
        for key in ("music", "video"):
            with patch.object(life.fast_clock, "read_clock_text", return_value="2026-12-04 21:30:00"), \
                    patch.object(life, "set_system_datetime") as setter:
                life._bump_clock_for_interval(Mock(), Mock(), life.CARDS[key],
                                              {"min_interval": "2026-12-04 21_30_00", "min_interval_need": 7200})
                self.assertEqual(setter.call_args.args[2:], (dt.date(2026, 12, 5), 10, 0))

    def test_qq_has_no_two_hour_cooldown(self):
        with patch.object(life, "_bump_clock_for_interval") as bump:
            self.assertEqual(life._handle_blocker(Mock(), Mock(), life.CARDS["qqmusic"],
                                                  {"blocked": "21"}, dt.date(2026, 12, 4), 13, 0, 0),
                             (dt.date(2026, 12, 4), False))
            bump.assert_not_called()

    def test_country_failure_does_not_restart_brain_or_reset_frequency(self):
        info = {**life.CARDS["music"], "preserve_frequency": True}
        with patch.object(life, "ensure_country_cn") as country:
            result = life._handle_blocker(Mock(), Mock(), info, {"blocked": "29"},
                                          dt.date(2026, 12, 4), 10, 0, 0)
        self.assertEqual(result, (dt.date(2026, 12, 4), False))
        country.assert_not_called()

    def test_daily_quota_uses_earliest_next_day_window(self):
        for key, expected in (("qqmusic", (0, 0)), ("music", (10, 0)), ("video", (10, 0))):
            with patch.object(life, "set_system_datetime") as setter:
                life._jump_next_day(Mock(), Mock(), life.CARDS[key], dt.date(2026, 12, 4), 18, 30)
                self.assertEqual(setter.call_args.args[2:], (dt.date(2026, 12, 5), *expected))

    def test_explicit_app_is_installed_from_its_own_package(self):
        dev, runner = Mock(), Mock()
        with patch.object(life, "_pkg_installed", return_value=False), \
                patch.object(life.apk_share, "find", return_value="selected.apk") as find, \
                patch.object(life, "_install_from_share") as install:
            chosen = life._ensure_installed(dev, runner, life.CARDS["video"], "tv.danmaku.bili")
            self.assertEqual(chosen, "tv.danmaku.bili")
            find.assert_called_once_with("tv.danmaku.bili")
            self.assertEqual(install.call_args.args[2], "tv.danmaku.bili")

    def test_updated_instagram_is_not_confused_with_hidden_system_stub(self):
        dev = Mock()
        dev.shell.side_effect = ["package:/data/app/instagram/base.apk", "versionName=457.0\nversionName=stub (136)"]
        self.assertTrue(life._pkg_installed(dev, "com.instagram.android"))
        dev.shell.side_effect = ["package:/system/instagram.apk", "versionName=stub (136)"]
        self.assertFalse(life._pkg_installed(dev, "com.instagram.android"))

    def test_removed_kuwo_request_stops_without_touching_phone(self):
        for package in ("com.kuwo.kwmusic", "cn.kuwo.player"):
            dev = Mock()
            with self.assertRaisesRegex(life.UiError, "选项已取消"):
                life.run(dev, card="music", pkg=package)
            self.assertEqual(dev.mock_calls, [])

    def test_xapk_abi_is_read_from_nested_base_and_config_apks(self):
        base = io.BytesIO()
        with zipfile.ZipFile(base, "w") as z:
            z.writestr("lib/arm64-v8a/libmusic.so", b"test")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.xapk"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("manifest.json", json.dumps({"package_name": "example.music"}))
                z.writestr("base.apk", base.getvalue())
            self.assertEqual(life.apk_share.abi_of(path), {"arm64-v8a": 1})


if __name__ == "__main__":
    unittest.main()
