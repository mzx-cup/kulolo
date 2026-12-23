"""离线回归：python -m unittest tools.test_visha_music，不连接手机。"""
import unittest
from unittest.mock import Mock, patch

import app.cards.card_probe as card_probe
from app.devices.phone_ctl import Node, UiError
import app.scenarios.scenario_visha_music as visha


def node(text="", desc="", box=(0, 0, 0, 0), cls="android.widget.TextView", rid="", pkg=""):
    a, b, c, d = box
    return Node({"text": text, "content-desc": desc, "class": cls,
                 "resource-id": rid, "bounds": f"[{a},{b}][{c},{d}]", "package": pkg})


def actual_card_nodes():
    return [
        node(desc="智慧建议", box=(546, 195, 1032, 721),
             cls="com.transsion.launcher3.LauncherAppWidgetHostView"),
        node(desc="视频", box=(572, 221, 1006, 655)),
        node(text="音乐与视频", box=(614, 475, 964, 535),
             rid=f"{visha.PACKAGE}:id/smart_suggest_title"),
        node(text="智慧建议", box=(572, 655, 1006, 721)),
    ]


class CardTests(unittest.TestCase):
    def test_localized_title_is_recognized_by_resource_id(self):
        for label in ("Music & Videos", "الموسيقى والفيديو"):
            with self.subTest(label=label):
                nodes = actual_card_nodes()
                nodes[2] = node(text=label, box=nodes[2].bounds,
                                rid=f"{visha.PACKAGE}:id/smart_suggest_title")
                self.assertEqual(visha.actual_card_on_page(nodes, 1080, 2364).text, label)
                self.assertIsNone(visha.actual_card_on_page(nodes[1:], 1080, 2364))

    def test_actual_card_requires_visha_resource_and_visible_host(self):
        nodes = actual_card_nodes()
        hit = visha.actual_card_on_page(nodes, 1080, 2364)
        self.assertEqual(hit.box, (572, 221, 1006, 655))
        self.assertEqual(hit.text, "音乐与视频")
        self.assertIsNone(visha.actual_card_on_page(nodes[1:], 1080, 2364))
        self.assertIsNone(visha.actual_card_on_page([
            nodes[0], node(text="音乐与视频", box=(614, 475, 964, 535))
        ], 1080, 2364))
        self.assertIsNone(visha.actual_card_on_page(nodes, 500, 2364))

    @patch.object(visha, "_pause")
    def test_find_card_uses_existing_desktop_widget(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        dev.dump.return_value = actual_card_nodes()
        self.assertEqual(visha._locate_suggest_page(dev, Mock()), dev.dump.return_value)
        dev.tap_node.assert_not_called()
        dev.swipe.assert_not_called()
        dev.key.assert_not_called()

    @patch.object(visha, "_pause")
    def test_locate_widget_after_home_stays_on_wrong_page(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        nodes = actual_card_nodes()
        dev.dump.side_effect = [[], [], nodes]
        self.assertEqual(visha._locate_suggest_page(dev, Mock()), nodes)
        dev.key.assert_called_once_with(visha.KEY_HOME)
        dev.swipe.assert_called_once()

    @patch.object(visha, "_pause")
    def test_watch_only_swipes_stack_vertically(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        dev.dump.return_value = [node(desc="智慧建议", box=(546, 195, 1032, 721))]
        with patch.object(visha.time, "monotonic", side_effect=[0, .5, 2]):
            self.assertIsNone(visha._watch_actual_card(dev, Mock(), 1))
        args = dev.swipe.call_args.args
        self.assertEqual(args[0], args[2])
        self.assertNotEqual(args[1], args[3])

    @patch.object(visha, "_pause")
    def test_watch_reaches_third_stacked_card(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        filler = [node(desc="智慧建议", box=(546, 195, 1032, 721))]
        dev.dump.side_effect = [filler, filler, actual_card_nodes()]
        hit = visha._watch_actual_card(dev, Mock(), 60)
        self.assertEqual(hit.text, "音乐与视频")
        self.assertEqual(dev.swipe.call_count, 2)
        self.assertEqual(dev.swipe.call_args_list[0], dev.swipe.call_args_list[1])

    def test_cutout_keeps_detected_ratio_and_pixels(self):
        from io import BytesIO
        from PIL import Image
        image = Image.new("RGB", (1080, 2400), "red")
        image.paste("blue", (572, 400, 1006, 655))
        source = BytesIO()
        image.save(source, format="PNG")
        result = Image.open(BytesIO(visha.cutout_card(
            source.getvalue(), (572, 221, 1006, 655))))
        self.assertEqual(result.size, (434, 434))
        self.assertEqual(result.getpixel((200, 50)), (255, 0, 0, 255))
        self.assertEqual(result.getpixel((200, 300)), (0, 0, 255, 255))
        self.assertLess(result.getpixel((0, 0))[3], 10)


class TriggerTests(unittest.TestCase):
    def test_widget_service_missing_refreshes_and_retries_same_rule(self):
        dev = Mock()
        dev.shell.return_value = "package:/system/app/Visha.apk"
        eligible = {"can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}
        hit = card_probe.CardHit("home", "音乐与视频", "音乐与视频")
        with patch.object(visha, "_prepare"), \
             patch.object(visha, "prepare_first_launch"), \
             patch.object(visha.locale_switch, "read_locale", return_value="zh-CN"), \
             patch.object(visha, "query_music_eligibility", return_value=eligible), \
             patch.object(visha, "_trigger_and_watch", side_effect=[
                 visha.VishaConfigError("Visha 缺少 WidgetService"),
                 (hit, eligible)]) as trigger, \
             patch.object(visha, "refresh_cloud_config", return_value=True) as refresh:
            result = visha.run(dev, confirm_fn=Mock(return_value=True))
        self.assertTrue(result["ok"])
        self.assertEqual(trigger.call_count, 2)
        refresh.assert_called_once_with(dev, trigger.call_args.args[1], required="getWidgetService")

    @patch.object(visha, "_pause")
    @patch.object(visha.locale_switch, "read_locale", return_value="ar-SA")
    @patch.object(visha.card_inject, "ensure_demo_host")
    def test_localized_cloud_refresh_uses_production_button(self, _host, _locale, _pause):
        dev, runner = Mock(), Mock()
        prod = node(rid="rb_prod")
        prod.attrs["checked"] = "true"
        button = node(rid="btn_update_tcs_cloud_data")
        dev.screen_size.return_value = (1080, 2364)
        dev.dump.return_value = [prod, button]
        dev.find_opt.side_effect = lambda nodes=None, rid="": (
            prod if rid == "rb_prod" else button if rid == "btn_update_tcs_cloud_data" else None)
        dev.find.return_value = button
        # refresh_localized_config 会先取一次设备时间来拼 logcat -T，Mock 默认返回
        # Mock 对象会让 shlex.quote 抛 TypeError，这里给回真实格式的字符串。
        dev.shell.return_value = "12-04 14:00:00.000"
        dev.shell_timeout.return_value = (
            "getIntentDefinition response=IntentDefinitionResponse(code=0)\n"
            "getWidgetService response=WidgetServiceResponse(code=0)")
        visha.refresh_cloud_config(dev, runner)
        dev.tap_node.assert_called_once_with(button)
        self.assertIn("已响应", runner.ok.call_args.args[0])

    def test_new_home_without_logo_is_ready(self):
        home = [node(rid=rid, pkg=visha.PACKAGE) for rid in (
            "main_local_player", "os_foot_opt_bar_container")]
        self.assertTrue(visha._on_visha_home(home))
        self.assertFalse(visha._on_visha_home(home[:1]))
        self.assertFalse(visha._on_visha_home([node(rid="tv_logo_text", pkg="other.app")]))

    def test_rendering_failure_is_scoped_to_current_visha_intent(self):
        dev = Mock()
        dev.shell.return_value = "filter by service not found, intentId=transsion.intent.aitips.AITIPS_Visha_Music"
        self.assertIn("WidgetService", visha.renderer_failure(dev, "12-03 16:00:00.000"))
        self.assertIn("-T '12-03 16:00:00.000'", dev.shell.call_args.args[0])
        self.assertIn("grep 'AITIPS_Visha_Music'", dev.shell.call_args.args[0])

    def test_first_launch_allows_system_permissions_but_not_other_app_dialogs(self):
        dev, runner = Mock(), Mock()
        allow = node(text="允许", rid="permission_allow_button", pkg="com.google.android.permissioncontroller")
        self.assertTrue(visha._allow_first_launch_dialog(dev, runner, [allow]))
        dev.tap_node.assert_called_once_with(allow)
        dev.reset_mock()
        other = node(text="同意", rid="os_auto_aj_right_btn", pkg="com.other.app")
        self.assertFalse(visha._allow_first_launch_dialog(dev, runner, [other]))
        dev.tap_node.assert_not_called()

    @patch.object(visha, "_pause")
    def test_enabled_file_permission_is_not_toggled_off(self, _pause):
        dev = Mock()
        home = node(text="视频", rid="tv_logo_text", pkg=visha.PACKAGE)
        switch = node(rid="switchWidget", cls="android.widget.Switch", pkg="com.android.settings")
        switch.attrs["checked"] = "true"
        dev.dump.side_effect = [[home], [switch]]
        dev.focus.return_value = "com.android.settings/.Settings$AppManageExternalStorageActivity"
        visha.prepare_first_launch(dev, Mock())
        dev.tap_node.assert_not_called()

    def test_signed_provider_is_unknown_until_native_query(self):
        dev = Mock()
        dev.shell.return_value = "Permission Denial requires com.transsion.magicshow.permission.ACCESS_SMARTCARD"
        result = visha.query_music_eligibility(dev)
        self.assertIsNone(result["can_show"])
        self.assertTrue(result["provider_protected"])
        dev.shell.return_value = ("query ok pkg=com.transsion.atomicbrain arg=music_reactivate "
                                  "canShow=true hit=SEARCH>=3 deepLink=visha://local_play")
        self.assertTrue(visha.query_native_eligibility(dev, "12-03 16:00:00.000")["can_show"])
        dev.shell.return_value = ("query ok pkg=com.transsion.atomicbrain arg=music_reactivate "
                                  "canShow=false hit= deepLink= reason=no_qual_snapshot")
        self.assertFalse(visha.query_native_eligibility(dev, "12-03 16:00:00.000")["can_show"])
    @patch.object(visha, "_pause")
    def test_protected_provider_accepts_fresh_recompute_after_search(self, _pause):
        dev = Mock()
        def shell(cmd):
            if "getprop" in cmd:
                return "hios17.1.0"
            if "MusicVideoReactivateEvaluator" in cmd:
                return "recompute canShow=true hit=SEARCH>=3 deepLink=visha://local_play?media_id=163 actionHit=SEARCH"
            return ""
        dev.shell.side_effect = shell
        dev.dump.return_value = []
        dev.find_opt.return_value = None
        with patch.object(visha, "query_music_eligibility", return_value={
                "can_show": None, "hit_reasons": "", "provider_protected": True, "raw": "protected"}):
            result = visha.prepare_music_eligibility(dev, Mock())
        self.assertTrue(result["can_show"])
        self.assertEqual(result["source"], "visha_recompute")
        self.assertEqual(dev.tap_by.call_count, 2)
        self.assertFalse(any("input text" in c.args[0] for c in dev.shell.call_args_list))

    @patch.object(visha, "_pause")
    def test_prepare_creates_playable_audio_without_clearing_state(self, _pause):
        import io
        import wave
        dev = Mock()
        dev.shell.side_effect = lambda cmd: "hios17.1.0" if "getprop" in cmd else ""
        dev.dump.return_value = []
        dev.find_opt.return_value = None
        with patch.object(visha, "query_music_eligibility", return_value={
                "can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}):
            result = visha.prepare_music_eligibility(dev, Mock())
        self.assertTrue(result["can_show"])
        source, destination = dev.d.sync.push.call_args.args
        with wave.open(io.BytesIO(source.getvalue()), "rb") as audio:
            self.assertEqual(audio.getnframes() / audio.getframerate(), 2)
            self.assertEqual(audio.getnchannels(), 1)
        self.assertEqual(destination, "/sdcard/Music/Visha_Music_Test.wav")
        commands = [c.args[0] for c in dev.shell.call_args_list]
        self.assertFalse(any("pm clear" in c or "set-time" in c for c in commands))

    @patch.object(visha, "_pause")
    def test_retry_only_when_service_explicitly_did_not_start(self, _pause):
        send = Mock(side_effect=["Error: Not found; no service started.", "Starting service: Intent {}"])
        self.assertTrue(visha.card_inject.dispatch_ok(visha._deliver(Mock(), Mock(), send)))
        self.assertEqual(send.call_count, 2)
        send = Mock(return_value="Starting service: Intent {}")
        visha._deliver(Mock(), Mock(), send)
        send.assert_called_once()

    def test_interval_diagnosis_uses_current_visha_rule_thread(self):
        dev = Mock()
        dev.shell_timeout.return_value = (
            "12-07 10:55:00.708 4098 4577 I TAB.RuleManager: AND not match:sb=9, ruleId=10105\n"
            "12-07 10:55:00.709 4098 4577 I TAB.MinTimeIntervalAbility: isAbilityMatch:formatStr=2026-12-07 12_35_51\n"
            "12-07 10:55:00.709 4098 4577 I TAB.MinTimeIntervalAbility: isAbilityMatch:value=2 type=HOUR\n"
            "12-07 10:55:00.709 4098 4577 I TAB.RuleManager: AND not match:sb=9,13,18,21, ruleId=10104"
        )
        self.assertIn("12月07日 14:35:51", str(visha.min_interval_blocker(dev, "12-07 10:55:00.000")))
        first = dev.shell_timeout.return_value
        dev.shell_timeout.return_value = first + "\n12-07 10:55:00.710 4098 4576 I TAB.RuleManager: sendIntent ruleId=10104"
        self.assertIsNone(visha.min_interval_blocker(dev, "12-07 10:55:00.000"))
        dev.shell_timeout.return_value = first.replace("ruleId=10104", "ruleId=10057")
        self.assertIsNone(visha.min_interval_blocker(dev, "12-07 10:55:00.000"))

    def test_interval_retry_advances_to_rule_timestamp_and_retries(self):
        from datetime import datetime

        dev = Mock()
        dev.shell.return_value = "package:/system/app/Visha.apk"
        eligible = {"can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}
        hit = card_probe.CardHit("home", "音乐与视频", "音乐与视频")
        blocked = visha.VishaIntervalError("两小时间隔未满", datetime(2026, 12, 7, 14, 35, 51))
        with patch.object(visha, "_prepare"), \
             patch.object(visha, "prepare_first_launch"), \
             patch.object(visha.locale_switch, "read_locale", return_value="zh-CN"), \
             patch.object(visha, "query_music_eligibility", return_value=eligible), \
             patch.object(visha, "_trigger_and_watch", side_effect=[blocked, (hit, eligible)]) as trigger, \
             patch.object(visha.fast_clock, "read_clock_text", return_value="2026-12-07 10:55:00"), \
             patch.object(visha.fast_clock, "set_datetime", return_value=True) as advance, \
             patch.object(visha, "_pause"):
            result = visha.run(dev, confirm_fn=Mock(return_value=True))
        self.assertEqual(trigger.call_count, 2)
        self.assertEqual(advance.call_args.args[1:4], (blocked.retry_at.date(), 14, 35))
        self.assertEqual(advance.call_args.kwargs, {"second": 53, "pulse": False})
        self.assertEqual(result["interval_retry_at"], "2026-12-07 14:35:53")

    def test_day_quota_detector_ignores_other_rule_lines(self):
        dev = Mock()
        dev.shell_timeout.return_value = ("I/TAB.DayCountAbility: isAbilityMatch:value=2 count=2\n"
                                        "I/TAB.RuleManager: AND not match ruleId=10104")
        self.assertTrue(visha.day_quota_exhausted(dev))
        dev.shell_timeout.return_value = ("I/TAB.DayCountAbility: isAbilityMatch:value=2 count=2\n"
                                        "I/TAB.RuleManager: AND not match ruleId=10057")
        self.assertFalse(visha.day_quota_exhausted(dev))
        dev.shell_timeout.return_value = "I/TAB.DayCountAbility: isAbilityMatch:value=2 count=1"
        self.assertFalse(visha.day_quota_exhausted(dev))

    def test_provider_false_true_and_unknown_are_distinguished(self):
        dev = Mock()
        dev.shell.return_value = "Result: Bundle[{hit_reasons=, is_can_show_music=false}]"
        self.assertIs(visha.query_music_eligibility(dev)["can_show"], False)
        dev.shell.return_value = ("Result: Bundle[{hit_reasons=SEARCH>=3, "
                                  "is_can_show_music=true}]")
        result = visha.query_music_eligibility(dev)
        self.assertIs(result["can_show"], True)
        self.assertEqual(result["hit_reasons"], "SEARCH>=3")
        dev.shell.return_value = "Error: Permission Denial"
        self.assertIsNone(visha.query_music_eligibility(dev)["can_show"])

    def test_failed_preparation_stops_before_trigger(self):
        dev = Mock()
        dev.shell.return_value = "package:/app/visha.apk"
        with patch.object(visha, "_prepare"), \
                patch.object(visha, "prepare_first_launch"), \
                patch.object(visha, "query_music_eligibility", return_value={
                    "can_show": False, "hit_reasons": "", "raw": "false"}), \
                patch.object(visha, "prepare_music_eligibility", side_effect=UiError("资格仍不足")) as prepare, \
                patch.object(visha, "dispatch_app_suggest") as dispatch:
            with self.assertRaisesRegex(UiError, "资格仍不足"):
                visha.run(dev)
            prepare.assert_called_once()
            dispatch.assert_not_called()
        self.assertEqual(dev.stayon.call_args.args, (False,))

    def run_case(self, headset="connected", hit=True, dispatched=True, eligible=True):
        dev = Mock()
        dev.shell.return_value = "package:/data/app/visha/base.apk"
        dev.shell_timeout.return_value = ""
        dev.screenshot_png.return_value = b"diagnostic screenshot"
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        dev.dump.return_value = actual_card_nodes()
        events = []

        def app(*_args):
            events.append("app")
            return "Starting service: Intent {}" if dispatched else "Error: not found"

        def headset_event(_dev, _kind, data):
            events.append(data["state"])
            return "Starting service: Intent {}"

        found = card_probe.CardHit(
            "home", "音乐与视频", "音乐与视频", box=(572, 221, 1006, 655)
        ) if hit else None
        confirm = Mock(return_value=True)
        with patch.object(visha, "_prepare"), \
                patch.object(visha, "prepare_first_launch"), \
                patch.object(visha, "query_music_eligibility", return_value={
                    "can_show": eligible, "hit_reasons": "SEARCH>=3", "raw": str(eligible)}), \
                patch.object(visha, "prepare_music_eligibility", return_value={
                    "can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}) as prepare, \
                patch.object(visha, "day_quota_exhausted", return_value=False), \
                patch.object(visha.card_inject, "resolve_channel", return_value=(
                    "com.example.tpk.client/.RuleMockService", "core.intent.action.DISPATCH_EVENT")), \
                patch.object(visha, "dispatch_app_suggest", side_effect=app), \
                patch.object(visha, "_dispatch_event", side_effect=headset_event), \
                patch.object(visha, "_watch_actual_card", return_value=found):
            if hit and dispatched:
                result = visha.run(dev, headset=headset, confirm_fn=confirm)
                self.assertTrue(result["ok"])
                self.assertEqual(result["actual_layout"], "2×2")
                self.assertIs(confirm.call_args.args[0].pre_hit, found)
                self.assertEqual(prepare.call_count, 0 if eligible else 1)
            else:
                with self.assertRaises(UiError):
                    visha.run(dev, headset=headset, confirm_fn=confirm)
                confirm.assert_not_called()
        self.assertEqual(dev.stayon.call_args.args, (False,))
        return events

    def test_connection_order_and_keep_mode(self):
        self.assertEqual(self.run_case(), ["app", 1])
        self.assertEqual(self.run_case("disconnected"), [0, "app"])
        self.assertEqual(self.run_case("keep"), ["app"])

    def test_false_eligibility_is_prepared_then_dispatched(self):
        self.assertEqual(self.run_case(eligible=False), ["app", 1])

    def test_quota_uses_current_run_and_same_rule_thread(self):
        dev = Mock()
        dev.shell_timeout.return_value = (
            "12-03 10:00:01.001 10 11 I TAB.DayCountAbility: value=2 count=2\n"
            "12-03 10:00:01.002 10 12 I TAB.RuleManager: AND not match ruleId=10104\n"
            "12-03 10:00:01.003 10 11 I TAB.RuleManager: AND not match ruleId=10057")
        self.assertFalse(visha.day_quota_exhausted(dev, "12-03 10:00:00.000"))
        self.assertIn("-T '12-03 10:00:00.000'", dev.shell_timeout.call_args.args[0])
        dev.shell_timeout.return_value = dev.shell_timeout.return_value.replace("ruleId=10057", "ruleId=10104")
        self.assertTrue(visha.day_quota_exhausted(dev, "12-03 10:00:00.000"))

    def test_service_delivery_alone_is_not_success(self):
        self.run_case(hit=False)
        self.assertEqual(self.run_case(dispatched=False), ["app"])

    def test_invalid_params_do_not_touch_device(self):
        dev = Mock()
        for params in ({"headset": "unknown"}, {"wait_sec": 4}, {"wait_sec": 301}):
            with self.assertRaises(UiError):
                visha.run(dev, **params)
        self.assertEqual(dev.mock_calls, [])

    def test_rule_switch_is_restored_before_trigger(self):
        """规则开关被关成 0 时 brain 会 isRuleSkip 跳过 10104，发事件也不出卡。"""
        dev = Mock()
        switch_state = {"value": "0"}

        def shell(cmd, *args, **kwargs):
            if "pm path" in cmd:
                return "package:/data/app/visha/base.apk"
            if "settings get global atomic_switch_item_aitips_visha_music" in cmd:
                return switch_state["value"]
            if "settings put global atomic_switch_item_aitips_visha_music 1" in cmd:
                switch_state["value"] = "1"
                return ""
            return ""

        dev.shell.side_effect = shell
        dev.shell_timeout.return_value = ""
        dev.screenshot_png.return_value = b"diagnostic screenshot"
        dev.screen_size.return_value = (1080, 2364)
        dev.launcher_visible.return_value = True
        dev.dump.return_value = actual_card_nodes()
        found = card_probe.CardHit("home", "音乐与视频", "音乐与视频", box=(572, 221, 1006, 655))
        with patch.object(visha, "_prepare"), \
                patch.object(visha, "prepare_first_launch"), \
                patch.object(visha, "query_music_eligibility", return_value={
                    "can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}), \
                patch.object(visha, "day_quota_exhausted", return_value=False), \
                patch.object(visha.card_inject, "resolve_channel", return_value=(
                    "com.example.tpk.client/.RuleMockService", "core.intent.action.DISPATCH_EVENT")), \
                patch.object(visha, "dispatch_app_suggest", return_value="Starting service: Intent {}"), \
                patch.object(visha, "_dispatch_event",
                             return_value="Starting service: Intent {}"), \
                patch.object(visha, "_watch_actual_card", return_value=found):
            result = visha.run(dev, headset="disconnected", confirm_fn=Mock(return_value=True))
        self.assertTrue(result["ok"])
        self.assertTrue(result["rule_switch"])
        shells = " ".join(str(c) for c in dev.shell.call_args_list)
        self.assertIn("settings put global atomic_switch_item_aitips_visha_music 1", shells)


class OneClickQuotaTests(unittest.TestCase):
    def test_runs_again_when_the_next_day_is_also_full(self):
        from app.runtime import context, registry, runner
        from types import SimpleNamespace

        sid = "visha_music_suggest"
        session = context.Session("unit-visha")
        dev = Mock()
        session.dev = dev
        quota_error = "未识别到 Visha 音乐卡：本轮规则 10104 的 DayCountAbility 已达当日上限"

        failures = iter([quota_error] * 6)

        def scenario_run(*args, **kwargs):
            error = next(failures, None)
            if error is not None:
                raise visha.VishaQuotaError(error)
            session.confirm_state["ok"] = True
            return {"ok": True}

        run = Mock(side_effect=scenario_run)
        scenario = dict(registry.SCENARIOS_BY_ID[sid], module=SimpleNamespace(run=run))
        with patch.dict(registry.SCENARIOS_BY_ID, {sid: scenario}), \
             patch.object(runner, "_session", return_value=session), \
             patch.object(runner, "_peek_session", return_value=session), \
             patch.object(runner, "get_device", return_value=dev), \
             patch.object(runner, "_pause_sec"), \
             patch.object(runner.freq_control, "advance", return_value=True) as advance, \
             patch.object(runner.freq_control, "apply_clear") as clear, \
             patch.object(runner.fast_clock, "restore_auto_time") as restore, \
             patch.object(runner.fast_clock, "read_auto_time", return_value="0"), \
             patch.object(runner.fast_clock, "read_clock_text", return_value="2026-12-05 10:00:00"), \
             patch.object(runner.scenario_power_outage, "restore_region_after_run"), \
             patch.object(runner.run_history, "record_run"):
            runner._run_scenario("unit-visha", sid, {})

        self.assertIsNone(session.run["error"])
        self.assertEqual(run.call_count, 7)
        self.assertEqual([call.args[1:] for call in advance.call_args_list], [("day", 1)] * 6)
        self.assertTrue(all(call.args[1] == "none" for call in clear.call_args_list))
        restore.assert_not_called()
        self.assertTrue(session.run["result"]["confirmed_ok"])
        self.assertEqual(session.run["result"]["shifted"], 6)


if __name__ == "__main__":
    unittest.main()
