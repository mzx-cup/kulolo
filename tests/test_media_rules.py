"""媒体卡频控、选包与 Instagram 占位包回归。"""
import datetime as dt
import io
import json
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import app.scenarios.scenario_life_card as life


class MediaRuleTests(unittest.TestCase):
    def test_qqmusic_existing_card_skips_dispatch_and_clock(self):
        dev = Mock()
        hit = Mock()
        with patch.object(life, "_prepare"), patch.object(life, "_card_visible", return_value=hit), \
                patch.object(life, "_fire_probe") as fire, patch.object(life, "set_system_datetime") as clock:
            result = life.run(dev, card="qqmusic", confirm_fn=lambda r: r.pre_hit is hit)
        self.assertTrue(result["existing_card"])
        fire.assert_not_called()
        clock.assert_not_called()

    def test_qqmusic_requires_missing_card_and_full_count(self):
        from contextlib import ExitStack
        for hit, count, jump in ((Mock(), 2, False), (None, 1, False), (None, 2, True)):
            with self.subTest(count=count, jump=jump), ExitStack() as stack:
                def stub(name, **kw):
                    return stack.enter_context(patch.object(life, name, **kw))
                for name in ("_prepare", "prepare_prod_cloud"):
                    stub(name)
                stack.enter_context(patch.object(life.time, "sleep"))
                stack.enter_context(patch.object(life.fast_clock, "read_clock_text",
                                                 return_value="2026-12-22 14:26:00"))
                stub("_ensure_installed", return_value="com.tencent.qqmusic")
                stub("_card_visible", return_value=None)
                probe = dict(country="CN", usage=1801000, matched=False, blocked="22",
                             day_counts=[("2", str(count))])
                stub("_fire_probe", return_value=probe)
                check = stub("_recover_qqmusic", return_value=hit)
                setter = stub("set_system_datetime", side_effect=life.UiError("test jump"))
                if hit:
                    dev = Mock()
                    dev.screenshot_png.return_value = b"png"
                    self.assertTrue(life.run(dev, card="qqmusic")["existing_card"])
                else:
                    with self.assertRaisesRegex(life.UiError, "test jump" if jump else "满额计数"):
                        life.run(Mock(), card="qqmusic")
                check.assert_called_once()
                self.assertEqual(setter.called, jump)

    def test_empty_carousel_does_not_authorize_clock_change(self):
        with patch.object(life.time, "sleep"), patch.object(life.card_probe, "find_card_fast", return_value=None):
            with self.assertRaisesRegex(life.UiError, "保留当前时间"):
                life._recover_qqmusic(Mock(), Mock(), before_clock_change=True)

    def test_video_template_failure_clears_both_services_once_and_retries(self):
        dev, runner, hit = Mock(), Mock(), object()
        info = {**life.CARDS["video"], "app": "com.ss.android.ugc.aweme"}
        dev.shell_timeout.side_effect = [
            "Success\n", "Success\n",
            "copyTpkThenUpdatePackageInfo: insert, tpkPackageInfo=TpkPackageInfo(serviceId=84845, dataVersion=1)",
        ]
        with patch.object(life, "_watch_card", side_effect=[life._VideoTemplateMissing("84845"), hit]) as watch, \
                patch.object(life, "_fire_probe", return_value={"matched": True}) as fire:
            self.assertEqual(life._watch_video_card(dev, runner, info, 60), (hit, True))
        self.assertEqual(dev.shell_timeout.call_args_list[:2], [
            call("pm clear com.transsion.atomicbrain", timeout=30),
            call("pm clear com.transsion.atomiccore", timeout=30),
        ])
        fire.assert_called_once_with(dev, "com.ss.android.ugc.aweme", "10102")
        self.assertEqual(watch.call_count, 2)

    def test_video_intent_definition_failure_does_not_clear_services(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = f"filter by intentDefinition, intentId={life.VIDEO_INTENT}"
        with self.assertRaisesRegex(life.UiError, "缺少视频意图定义"):
            life._watch_video_card(dev, runner, life.CARDS["video"], 60)
        dev.shell_timeout.assert_not_called()

    def test_video_recovery_reports_clear_failure_without_retrying(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = f"filter by service not found, intentId={life.VIDEO_INTENT}"
        dev.shell_timeout.side_effect = ["Success", "Failed"]
        with patch.object(life, "_fire_probe") as fire, \
                self.assertRaisesRegex(life.UiError, "清除 com.transsion.atomiccore 未确认成功"):
            life._watch_video_card(dev, runner, life.CARDS["video"], 60)
        fire.assert_not_called()

    def test_only_requested_cards_require_prod_cloud(self):
        self.assertEqual(life.PROD_CLOUD_CARDS, {"navi", "tencent_navi", "baidu_navi", "audiobook", "qqmusic"})

    def test_switch_and_refresh_prod_cloud_before_going_home(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = ""
        dev.shell_timeout.return_value = "InsetsSource type=navigationBars frame=[0,2322][1080,2364] visible=true"
        prior = SimpleNamespace(attrs={"checked": "false"})
        selected = SimpleNamespace(attrs={"checked": "true"})
        config = SimpleNamespace(center=(250, 1800))
        cloud = SimpleNamespace(center=(250, 2260))
        dev.find_opt.side_effect = [prior, config, cloud]
        dev.find.return_value = selected
        with patch.object(life.card_inject, "ensure_demo_host"), \
                patch.object(life, "_prepare", return_value=(1080, 2364)), \
                patch.object(life, "cloud_environment_type", side_effect=[1, 0]), \
                patch.object(life, "_intent_config_replies", side_effect=[set(), {"IntentDefinitionResponse(code=0,"}]), \
                patch.object(life.time, "sleep"):
            life.prepare_prod_cloud(dev, runner)
        self.assertEqual([call.args[0] for call in dev.tap_node.call_args_list], [prior, config, cloud])
        self.assertIn("rb_prod", dev.find_opt.call_args_list[0].kwargs.get("rid", ""))
        dev.key.assert_called_once_with(life.KEY_HOME)

    def test_switch_and_refresh_test_cloud_before_going_home(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = ""
        dev.shell_timeout.return_value = "InsetsSource type=navigationBars frame=[0,2322][1080,2364] visible=true"
        prior = SimpleNamespace(attrs={"checked": "false"})
        selected = SimpleNamespace(attrs={"checked": "true"})
        config = SimpleNamespace(center=(250, 1800))
        cloud = SimpleNamespace(center=(250, 2260))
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

    def test_headset_preflight_uses_current_output_ports(self):
        for port, expected in (("BLUETOOTH_A2DP", 2), ("BLE_HEADSET", 2), ("WIRED_HEADPHONE", 1),
                               ("USB_HEADSET", 1), ("SPEAKER", None)):
            with self.subTest(port=port):
                dev = Mock()
                dev.shell_timeout.return_value = (
                    f"Available output devices (1):\n  1. Port ID: 1; {{AUDIO_DEVICE_OUT_{port}, @:}}\n"
                    "Available input devices (1):\n  1. {AUDIO_DEVICE_IN_WIRED_HEADSET, @:}\n"
                    "Volume history: AUDIO_DEVICE_OUT_BLUETOOTH_A2DP"
                )
                if expected is None:
                    with self.assertRaisesRegex(life.UiError, "未检测到已连接的耳机"):
                        life.require_music_headset(dev)
                else:
                    self.assertEqual(life.require_music_headset(dev), expected)

    def test_headset_events_use_firmware_transport_and_seed_generic_music(self):
        app = "com.netease.cloudmusic"
        for rule, headset_type in (("10023", 1), ("10042", 2)):
            with self.subTest(rule=rule):
                with patch.object(life, "require_music_headset", return_value=headset_type), \
                        patch.object(life, "_dispatch", return_value="Starting service: Intent { }") as dispatch, \
                        patch.object(life, "ensure_rule_window") as window, \
                        patch.object(life, "_read_rule_logs", return_value=""):
                    life._fire_probe(Mock(), app, rule, settle=0, trigger="headset")
                events = [(call.args[1], call.args[2]) for call in dispatch.call_args_list]
                self.assertEqual(events[-1], ("HEADSET_PLUG", {"state": headset_type, "type": headset_type}))
                self.assertTrue(dispatch.call_args.kwargs["foreground_demo_host"])
                if rule == "10042":
                    self.assertEqual(events[0], ("AppSuggestEvent", {"app_list": [app]}))
                    window.assert_called_once()
                else:
                    self.assertEqual(len(events), 1)

    def test_headset_music_reports_firmware_selected_app(self):
        logs = (
            "TAB.RuleSetting: isRuleSkip:ruleId=10042 key=music value=1\n"
            "TAB.AppUsagePeriodAbility: isAbilityMatch:value=com.google.android.apps.youtube.music matched,timeStr=2026-12-10 12_11_02\n"
            "TAB.RuleManager: parseRuleEntity:sendIntent ruleId=10042\n"
        )
        with patch.object(life, "require_music_headset", return_value=2), \
                patch.object(life, "_dispatch", return_value="Starting service: Intent { }"), \
                patch.object(life, "ensure_rule_window"), \
                patch.object(life, "_read_rule_logs", return_value=logs):
            probe = life._fire_probe(Mock(), "com.kugou.android", "10042", settle=0, trigger="headset")
        self.assertEqual(probe["usage_app"], "com.google.android.apps.youtube.music")
        with self.assertRaisesRegex(life.UiError, "没有选中指定的 com.kugou.android"):
            life._require_selected_music_app("com.kugou.android", probe)
        life._require_selected_music_app("com.google.android.apps.youtube.music", probe)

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

    def test_click_target_mismatch_reports_actual_package(self):
        """点卡跳到别的 App 必须明确报错，且不能把这张卡记成功。"""
        dev, runner = Mock(), Mock()
        hit = SimpleNamespace(box=(100, 200, 300, 400), text="为你推荐")
        info = {**life.CARDS["music"], "app": "com.kugou.android"}
        dev.window_info.return_value = ("mCurrentFocus=Window{1234 u0 com.google.android.apps.youtube.music/com.google.android.apps.youtube.music.MusicActivity}", False)
        dev.shell_timeout.return_value = (
            "START u0 {act=android.intent.action.MAIN cmp=com.google.android.apps.youtube.music/"
            ".MusicActivity} from uid 1000")
        with patch.object(life.card_probe, "find_card_fast", return_value=None):
            with self.assertRaisesRegex(life.UiError, "实际打开的是 com.google.android.apps.youtube.music"):
                life._verify_click_target(dev, runner, hit, info)
        dev.tap.assert_called_once_with(200, 300)
        dev.key.assert_called_with(life.KEY_HOME)

    def test_click_target_accepts_selected_package(self):
        dev, runner = Mock(), Mock()
        hit = SimpleNamespace(box=(100, 200, 300, 400), text="为你推荐")
        info = {**life.CARDS["music"], "app": "com.kugou.android"}
        dev.window_info.return_value = ("mCurrentFocus=Window{1234 u0 com.kugou.android/.MainActivity}", False)
        dev.shell_timeout.return_value = (
            "START u0 {act=android.intent.action.MAIN cmp=com.kugou.android/.MainActivity}")
        with patch.object(life.card_probe, "find_card_fast", return_value=None), \
                patch.object(life.time, "sleep"):
            self.assertEqual(
                life._verify_click_target(dev, runner, hit, info), "com.kugou.android")

    def test_click_target_skips_when_no_card_box(self):
        """量不到卡片框时不该盲点屏幕，也不该误报失败。"""
        dev, runner = Mock(), Mock()
        hit = SimpleNamespace(box=None, text="为你推荐")
        with patch.object(life.card_probe, "find_card_fast", return_value=None), \
                patch.object(life, "_focus_package") as focus:
            self.assertIsNone(
                life._verify_click_target(dev, runner, hit, life.CARDS["music"]))
        focus.assert_not_called()
        dev.tap.assert_not_called()

    def test_click_target_re_measures_card_box_before_tapping(self):
        """入库后来回切过窗口，点之前必须重新量框：旧坐标可能已经点空。"""
        dev, runner = Mock(), Mock()
        stale = SimpleNamespace(box=(10, 10, 20, 20), text="为你推荐")
        fresh = SimpleNamespace(box=(600, 300, 900, 600), text="为你推荐")
        info = {**life.CARDS["music"], "app": "com.kugou.android"}
        dev.window_info.return_value = ("mCurrentFocus=Window{1 u0 com.kugou.android/.Main}", False)
        dev.shell_timeout.return_value = "START u0 {cmp=com.kugou.android/.Main}"
        with patch.object(life.card_probe, "find_card_fast", return_value=fresh), \
                patch.object(life.time, "sleep"):
            life._verify_click_target(dev, runner, stale, info, "music")
        dev.tap.assert_called_once_with(750, 450)

    def test_launcher_focus_is_not_treated_as_click_result(self):
        """点卡没反应、还停在桌面时不能把 launcher 当成「已经打开了 App」。"""
        self.assertFalse(life._is_app_focus("com.transsion.launcher3"))
        self.assertFalse(life._is_app_focus("com.android.systemui"))
        self.assertFalse(life._is_app_focus(""))
        self.assertTrue(life._is_app_focus("com.kugou.android"))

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


    def test_playing_reports_blocker_without_touching_playback_by_default(self):
        dev, runner = Mock(), Mock()
        info = {**life.CARDS["video"], "app": "com.google.android.youtube"}
        with patch.object(life, "_stop_playback") as stop:
            with self.assertRaisesRegex(life.UiError, "能力 57"):
                life._handle_blocker(dev, runner, info, {"blocked": "57"},
                                     dt.date(2026, 12, 4), 10, 0, 0)
        stop.assert_not_called()
        dev.shell.assert_not_called()

    def test_playing_pauses_only_when_explicitly_allowed(self):
        dev, runner = Mock(), Mock()
        info = {**life.CARDS["video"], "app": "com.google.android.youtube",
                "stop_playback": life._wants_stop_playback("auto")}
        with patch.object(life, "_stop_playback") as stop:
            result = life._handle_blocker(dev, runner, info, {"blocked": "57"},
                                          dt.date(2026, 12, 4), 10, 0, 0)
        self.assertEqual(result, (dt.date(2026, 12, 4), True))
        stop.assert_called_once_with(dev, runner)

    def test_stop_playback_option_values(self):
        for value, expected in (("", False), (None, False), (False, False), ("0", False),
                                ("auto", True), (True, True), ("1", True)):
            with self.subTest(value=value):
                self.assertEqual(life._wants_stop_playback(value), expected)

    def test_video_defaults_to_no_pause_and_other_cards_keep_pausing(self):
        self.assertFalse(life._stop_playback_choice("video", ""))
        self.assertTrue(life._stop_playback_choice("video", "auto"))
        self.assertTrue(life._stop_playback_choice("music", ""))
        self.assertTrue(life._stop_playback_choice("qqmusic", None))

    def test_run_accepts_stop_playback_keyword(self):
        import inspect
        self.assertIn("stop_playback", inspect.signature(life.run).parameters)


if __name__ == "__main__":
    unittest.main()
