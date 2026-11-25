"""离线回归：python3 -m unittest tools.test_visha_music，不连接手机。"""
import unittest
from unittest.mock import Mock, patch

import card_probe
from phone_ctl import Node, UiError
import scenario_visha_music as visha


def node(text="", desc="", box=(0, 0, 0, 0), cls="android.widget.TextView"):
    a, b, c, d = box
    return Node({"text": text, "content-desc": desc, "class": cls,
                 "bounds": f"[{a},{b}][{c},{d}]"})


def desktop(wide=True, card="Songs & Shows"):
    box = (40, 200, 1040, 700) if wide else (40, 200, 540, 700)
    return [node(desc="AI Suggestions", box=box,
                 cls="com.transsion.launcher3.LauncherAppWidgetHostView"),
            node(text=card, box=(80, 300, 450, 420)),
            node(text="AI Suggestions", box=(80, 640, 450, 690))]


class WidgetTests(unittest.TestCase):
    def test_offscreen_widget_is_not_selected(self):
        for box in ((1120, 200, 2120, 700), (-1040, 200, -40, 700),
                    (40, 2500, 1040, 3000)):
            nodes = [node(desc="AI Suggestions", box=box,
                          cls="LauncherAppWidgetHostView")]
            self.assertEqual(visha.wide_widgets(nodes, 1080, 2400), [])

    @patch.object(visha, "_pause")
    def test_current_page_is_preserved_without_home_press(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        dev.dump.return_value = desktop()
        self.assertEqual(visha._find_desktop_widget(dev, Mock()), (40, 200, 1040, 700))
        dev.key.assert_not_called()
        dev.swipe.assert_not_called()

    @patch.object(visha, "_pause")
    def test_third_page_after_identical_first_two_pages(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        page = [0]
        dev.key.side_effect = lambda _: page.__setitem__(0, 0)
        dev.swipe.side_effect = lambda *args: page.__setitem__(0, page[0] + 1)
        dev.dump.side_effect = lambda: desktop() if page[0] == 2 else desktop(False)
        self.assertEqual(visha._find_desktop_widget(dev, Mock()), (40, 200, 1040, 700))
        self.assertEqual(page[0], 2)
        self.assertEqual(dev.swipe.call_count, 2)

    @patch.object(visha, "_pause")
    @patch.object(visha, "MAX_PAGES", 4)
    def test_reverse_direction_is_also_searched(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        page = [0]
        dev.key.side_effect = lambda _: page.__setitem__(0, 0)
        def swipe(a, _b, c, *_rest):
            page[0] = max(-2, min(2, page[0] + (1 if a > c else -1)))
        dev.swipe.side_effect = swipe
        dev.dump.side_effect = lambda: desktop() if page[0] == -2 else desktop(False)
        self.assertIsNotNone(visha._find_desktop_widget(dev, Mock()))
        self.assertEqual(page[0], -2)

    def test_auto_add_failure_requests_manual_setup_and_stops_before_dispatch(self):
        events = []
        dev = Mock()
        dev.shell.return_value = "package:/data/app/visha/base.apk"
        with patch.object(visha, "_prepare"), \
                patch.object(visha, "_try_ensure_wide_widget", side_effect=UiError("桌面没有空间")), \
                patch.object(visha, "dispatch_app_suggest") as dispatch:
            with self.assertRaisesRegex(UiError, "手动添加"):
                visha.run(dev, emit=events.append)
            dispatch.assert_not_called()
        setup = [e for e in events if e["t"] == "widget_setup_required"]
        self.assertEqual(len(setup), 1)
        self.assertIn("第二页、第三页", setup[0]["prompt"])
        self.assertEqual(setup[0]["detail"], "桌面没有空间")
        self.assertEqual(dev.stayon.call_args.args, (False,))

    def test_transport_failure_does_not_claim_widget_missing(self):
        runner = Mock()
        with patch.object(visha, "_try_ensure_wide_widget", side_effect=UiError("device offline")):
            with self.assertRaisesRegex(UiError, "device offline"):
                visha.ensure_wide_widget(Mock(), runner)
        runner.emit.assert_not_called()

    def test_saved_image_keeps_wide_ratio_and_pixels(self):
        from io import BytesIO
        from PIL import Image
        image = Image.new("RGB", (1080, 2400), "red")
        image.paste("blue", (40, 400, 1040, 640))
        source = BytesIO()
        image.save(source, format="PNG")
        result = Image.open(BytesIO(visha.cutout_card(source.getvalue(), (40, 200, 1040, 640))))
        self.assertEqual(result.size, (1000, 440))
        self.assertEqual(result.getpixel((500, 100)), (255, 0, 0, 255))
        self.assertEqual(result.getpixel((500, 400)), (0, 0, 255, 255))
        self.assertLess(result.getpixel((0, 0))[3], 10)

    def test_square_and_workspace_are_not_wide_hosts(self):
        self.assertEqual(visha.wide_widgets(desktop(False), 1080), [])
        nodes = [node(cls="TrWorkSpace", box=(0, 0, 1080, 2200)),
                 node(text="AI Suggestions", box=(40, 600, 1000, 680))]
        self.assertEqual(visha.wide_widgets(nodes, 1080), [])

    def test_wide_crop_does_not_use_square_or_other_widget_title(self):
        nodes = desktop(False) + desktop(True)
        box = visha.wide_widgets(nodes, 1080)[0]
        self.assertEqual(box, (40, 200, 1040, 700))
        self.assertEqual(visha._card_box(nodes, box), (40, 200, 1040, 640))

    def test_offscreen_and_ambiguous_preview_must_not_be_added(self):
        small = node(text="2×2", box=(400, 1100, 600, 1160))
        hidden_wide = node(text="4×2", box=(1400, 1100, 1600, 1160))
        wide = node(text="٤ × ٢", box=(400, 1100, 600, 1160))
        self.assertFalse(visha._selected_wide([small, hidden_wide], 1080, 2400))
        self.assertFalse(visha._selected_wide([small, wide], 1080, 2400))
        self.assertTrue(visha._selected_wide([wide], 1080, 2400))

    @patch.object(visha, "_pause")
    def test_existing_widget_never_opens_picker(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        dev.dump.return_value = desktop()
        with patch.object(visha, "_open_widgets") as picker:
            self.assertEqual(visha.ensure_wide_widget(dev, Mock()), (40, 200, 1040, 700))
            picker.assert_not_called()
        dev.tap_node.assert_not_called()

    @patch.object(visha, "_pause")
    def test_missing_widget_selects_next_size_and_verifies_addition(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        small = node(text="2×2", box=(400, 1000, 600, 1060))
        wide = node(text="4×2", box=(400, 1000, 600, 1060))
        add = node(text="添加到桌面", box=(300, 2000, 700, 2100))
        group = node(text="智慧建议", box=(100, 300, 800, 400))
        dev.dump.side_effect = [[group], [small, add], [wide, add]]
        with patch.object(visha, "_find_desktop_widget", side_effect=[None, (40, 200, 1040, 700)]), \
                patch.object(visha, "_open_widgets"):
            visha.ensure_wide_widget(dev, Mock())
        self.assertEqual([c.args[0] for c in dev.tap_node.call_args_list], [group, add])
        dev.swipe.assert_called_once()

    @patch.object(visha, "_pause")
    def test_clicking_add_is_not_success_without_desktop_host(self, _pause):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        dev.dump.side_effect = [
            [node(text="智慧建议")],
            [node(text="4x2", box=(400, 1000, 600, 1060)),
             node(text="添加到桌面")]]
        with patch.object(visha, "_find_desktop_widget", return_value=None), \
                patch.object(visha, "_open_widgets"), self.assertRaises(UiError):
            visha.ensure_wide_widget(dev, Mock())

    def test_card_only_matches_inside_wide_host(self):
        dev = Mock()
        dev.screen_size.return_value = (1080, 2400)
        for nodes in (desktop(False), desktop(True, "Visha"),
                      desktop(True, "专属音乐") + [
                          node(text="Songs & Shows", box=(40, 1700, 500, 1800))]):
            dev.dump.return_value = nodes
            self.assertIsNone(visha._watch(dev, Mock(), 0))
        dev.dump.return_value = desktop()
        hit = visha._watch(dev, Mock(), 0)
        self.assertEqual(hit.keyword, "Songs & Shows")
        self.assertEqual(hit.box, (40, 200, 1040, 640))


class TriggerTests(unittest.TestCase):
    def run_case(self, headset="connected", hit=True, dispatched=True):
        dev = Mock()
        dev.shell.return_value = "package:/data/app/visha/base.apk"
        dev.screenshot_png.return_value = b"diagnostic screenshot"
        events = []
        def app(*args):
            events.append("app")
            return "Starting service: Intent {}" if dispatched else "Error: not found"
        def headset_event(_dev, _kind, data):
            events.append(data["state"])
            return "Starting service: Intent {}"
        found = card_probe.CardHit("home", "Songs & Shows", "Songs & Shows") if hit else None
        confirm = Mock(return_value=True)
        with patch.object(visha, "_prepare"), patch.object(visha, "ensure_wide_widget"), \
                patch.object(visha, "dispatch_app_suggest", side_effect=app), \
                patch.object(visha, "_dispatch_event", side_effect=headset_event), \
                patch.object(visha, "_watch", return_value=found):
            if hit and dispatched:
                self.assertTrue(visha.run(dev, headset=headset, confirm_fn=confirm)["ok"])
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
