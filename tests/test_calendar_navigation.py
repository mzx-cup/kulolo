import datetime as dt
import unittest
from unittest.mock import Mock, patch
from app.devices.phone_ctl import Node, _match
import app.scenarios.scenario_birthday as calendar


def node(rid="", text="", desc=""):
    return Node({"resource-id": "com.transsion.calendar:id/" + rid, "text": text,
                 "content-desc": desc, "bounds": "[0,100][1080,1500]", "class": "android.view.View"})


def device(next_view):
    dev = Mock()
    dev.find_opt.side_effect = lambda nodes, **kwargs: next((n for n in nodes if _match(n, **kwargs)), None)
    dev.dump.return_value = next_view
    # _ctl_gate / _ctl_sleep 参与 deadline 算术，Mock 默认返回 Mock 会 TypeError。
    dev._ctl_gate.return_value = 0.0
    dev._ctl_sleep.return_value = 0.0
    return dev


class CalendarNavigationTest(unittest.TestCase):
    def test_new_month_view_with_more_button_is_not_detail(self):
        for rid in ("dateTitle", "vp_month", "vp_week", "fab_new_layout"):
            self.assertFalse(calendar._calendar_detail([node("btn_more"), node(rid)]))
        self.assertTrue(calendar._calendar_detail([node("btn_more"), node("toolbar_title", "Event Info")]))
        self.assertFalse(calendar._calendar_detail([Node({"resource-id": "other.app:id/btn_more"})]))

    def test_cross_month_swipes_instead_of_backing_out_to_launcher(self):
        before = [node("dateTitle", "2026年11月"), node("vp_month"), node("btn_more")]
        after = [node("dateTitle", "2026年12月"), node("vp_month"), node("btn_more"), node(desc="12月1日星期二")]
        dev = device(after)
        with patch.object(calendar, "_swipe_month") as swipe:
            self.assertEqual(calendar._ensure_calendar_month(dev, Mock(), dt.date(2026, 12, 1), before), after)
        swipe.assert_called_once()
        dev.key.assert_not_called()

    def test_real_detail_uses_one_back_and_returns_to_calendar(self):
        before = [node("btn_more"), node("toolbar_title", "Event Info")]
        after = [node("dateTitle", "2026年12月"), node("vp_month"), node(desc="12月1日星期二")]
        dev = device(after)
        with patch.object(calendar.time, "sleep"):
            calendar._ensure_calendar_month(dev, Mock(), dt.date(2026, 12, 1), before)
        dev.key.assert_called_once_with(calendar.KEY_BACK)

    def test_lost_calendar_relaunches_without_back_on_launcher(self):
        after = [node("dateTitle", "2026年12月"), node("vp_month"), node(desc="12月1日星期二")]
        dev = device(after); dev.focus.return_value = "com.transsion.launcher3/.Launcher"
        with patch.object(calendar, "launch_calendar", return_value=True) as launch:
            calendar._ensure_calendar_month(dev, Mock(), dt.date(2026, 12, 1), [node("tc_time")])
        launch.assert_called_once()
        dev.key.assert_not_called()


if __name__ == "__main__":
    unittest.main()
