"""离线回归：python -m unittest tools.test_visha_music，不连接手机。"""
import unittest
from unittest.mock import Mock, patch

import card_probe
from phone_ctl import Node, UiError
import scenario_visha_music as visha


def node(text="", desc="", box=(0, 0, 0, 0), cls="android.widget.TextView", rid=""):
    a, b, c, d = box
    return Node({"text": text, "content-desc": desc, "class": cls,
                 "resource-id": rid, "bounds": f"[{a},{b}][{c},{d}]"})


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
        hit = visha._find_actual_card(dev, Mock())
        self.assertEqual(hit.text, "音乐与视频")
        dev.tap_node.assert_not_called()
        dev.swipe.assert_not_called()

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
    def test_rule_diagnosis_reports_daily_quota(self):
        dev = Mock()
        dev.shell.return_value = (
            "I/TAB.DayCountAbility: isAbilityMatch:value=2 count=2\n"
            "I/TAB.RuleManager: isRuleMatch AND not match:sb=9,13,18,22, ruleId=10104"
        )
        self.assertIn("每日额度为 2", visha.diagnose_rule_miss(dev))

    def test_day_quota_detector_ignores_other_rule_lines(self):
        dev = Mock()
        dev.shell_timeout.return_value = "I/TAB.DayCountAbility: isAbilityMatch:value=2 count=2"
        self.assertTrue(visha.day_quota_exhausted(dev))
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

    def test_false_eligibility_stops_before_trigger_and_explains_usage(self):
        dev = Mock()
        dev.shell.return_value = "package:/app/visha.apk"
        with patch.object(visha, "_prepare"), \
                patch.object(visha, "query_music_eligibility", return_value={
                    "can_show": False, "hit_reasons": "", "raw": "false"}), \
                patch.object(visha, "dispatch_app_suggest") as dispatch:
            with self.assertRaisesRegex(UiError, "重复 3 次.*无需登录"):
                visha.run(dev)
            dispatch.assert_not_called()
        self.assertEqual(dev.stayon.call_args.args, (False,))

    def run_case(self, headset="connected", hit=True, dispatched=True):
        dev = Mock()
        dev.shell.return_value = "package:/data/app/visha/base.apk"
        dev.screenshot_png.return_value = b"diagnostic screenshot"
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
                patch.object(visha, "query_music_eligibility", return_value={
                    "can_show": True, "hit_reasons": "SEARCH>=3", "raw": "true"}), \
                patch.object(visha, "dispatch_app_suggest", side_effect=app), \
                patch.object(visha, "_dispatch_event", side_effect=headset_event), \
                patch.object(visha, "_watch_actual_card", return_value=found):
            if hit and dispatched:
                result = visha.run(dev, headset=headset, confirm_fn=confirm)
                self.assertTrue(result["ok"])
                self.assertEqual(result["actual_layout"], "2×2")
                self.assertIs(confirm.call_args.args[0].pre_hit, found)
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

    def test_service_delivery_alone_is_not_success(self):
        self.run_case(hit=False)
        self.assertEqual(self.run_case(dispatched=False), ["app"])

    def test_invalid_params_do_not_touch_device(self):
        dev = Mock()
        for params in ({"headset": "unknown"}, {"wait_sec": 4}, {"wait_sec": 301}):
            with self.assertRaises(UiError):
                visha.run(dev, **params)
        self.assertEqual(dev.mock_calls, [])


if __name__ == "__main__":
    unittest.main()
