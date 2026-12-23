"""跨国 / 跨城卡片：LocationEvent 投递失败预热重发 + TACS 意图定义缺行诊断。"""
import unittest
from unittest.mock import Mock, patch

import app.scenarios.scenario_cross_region as cross
from app.devices.phone_ctl import UiError


def _dev(shell_side_effect):
    dev = Mock()
    dev.serial = "TEST-SERIAL"
    dev.shell.side_effect = shell_side_effect
    return dev


class DispatchWarmRetryTests(unittest.TestCase):
    def test_success_first_try_does_not_warm(self):
        dev = _dev([])
        r = Mock()
        with patch.object(cross, "dispatch_location_event", return_value="Starting service: ok"), \
                patch.object(cross.card_inject, "warm_demo_host") as warm:
            out = cross._dispatch_with_warm_retry(dev, r, '{"country_code":"IN","city_code":""}')
        self.assertEqual(out, "Starting service: ok")
        warm.assert_not_called()

    def test_background_error_warms_force_and_resends(self):
        dev = _dev([])
        r = Mock()
        err = "Error: app is in background uid UidRecord{1502637 u0a314 CEM bg:+3m idle} caps=---------"
        with patch.object(cross, "dispatch_location_event", side_effect=[err, "Starting service: ok"]) as dispatch, \
                patch.object(cross.card_inject, "warm_demo_host") as warm:
            out = cross._dispatch_with_warm_retry(dev, r, "{}")
        self.assertEqual(out, "Starting service: ok")
        warm.assert_called_once_with(dev, r, force=True)
        self.assertEqual(dispatch.call_count, 2)

    def test_second_failure_returns_second_output(self):
        dev = _dev([])
        r = Mock()
        err1 = "Error: app is in background"
        err2 = "Error: still blocked"
        with patch.object(cross, "dispatch_location_event", side_effect=[err1, err2]), \
                patch.object(cross.card_inject, "warm_demo_host") as warm:
            out = cross._dispatch_with_warm_retry(dev, r, "{}")
        self.assertEqual(out, err2)
        warm.assert_called_once()

    def test_warm_failure_still_resends(self):
        dev = _dev([])
        r = Mock()
        with patch.object(cross, "dispatch_location_event", side_effect=["Error: x", "ok"]), \
                patch.object(cross.card_inject, "warm_demo_host", side_effect=RuntimeError("warm crashed")):
            out = cross._dispatch_with_warm_retry(dev, r, "{}")
        self.assertEqual(out, "ok")
        self.assertTrue(any("预热 DemoHost 失败" in str(c) for c in r.log.call_args_list))


class TacsDefinitionTests(unittest.TestCase):
    def test_result_one_is_present(self):
        dev = _dev(["Row: 0 result=1"])
        self.assertIs(cross._tacs_definition_present(dev, "x"), True)
        self.assertIn("atomicCheckIntentId/x", dev.shell.call_args.args[0])

    def test_result_zero_is_missing(self):
        dev = _dev(["Row: 0 result=0"])
        self.assertIs(cross._tacs_definition_present(dev, "x"), False)

    def test_query_error_is_unknown(self):
        dev = Mock()
        dev.shell.side_effect = RuntimeError("adb gone")
        self.assertIsNone(cross._tacs_definition_present(dev, "x"))

    def test_unexpected_output_is_unknown(self):
        dev = _dev(["No result found."])
        self.assertIsNone(cross._tacs_definition_present(dev, "x"))

    def test_any_candidate_present_passes(self):
        dev = _dev(["Row: 0 result=0", "Row: 0 result=1"])
        r = Mock()
        cross._ensure_intent_defined(dev, r, "mock_country")
        self.assertEqual(dev.shell.call_count, 2)

    def test_all_candidates_missing_raises_clear_error(self):
        dev = _dev(["Row: 0 result=0", "Row: 0 result=0"])
        r = Mock()
        with self.assertRaises(UiError) as ctx:
            cross._ensure_intent_defined(dev, r, "mock_country")
        msg = str(ctx.exception)
        self.assertIn("CROSS_BORDER_DATA_TRAFFIC", msg)
        self.assertIn("filter by intentDefinition", msg)
        self.assertIn("atomiccore", msg)

    def test_unknown_query_does_not_block(self):
        dev = _dev(["No result found.", "No result found."])
        r = Mock()
        cross._ensure_intent_defined(dev, r, "mock_country")
        self.assertTrue(any("跳过缺行判断" in str(c) for c in r.log.call_args_list))

    def test_city_methods_use_city_intent_candidates(self):
        self.assertEqual(cross.INTENT_CANDIDATES["mock_city_1148"][0],
                         "transsion.intent.aitips.AITIPS_CITY_INTRO")
        dev = _dev(["Row: 0 result=0", "Row: 0 result=0"])
        with self.assertRaises(UiError) as ctx:
            cross._ensure_intent_defined(dev, Mock(), "mock_city_1057")
        self.assertIn("AITIPS_CITY_INTRO", str(ctx.exception))


class RunMockFlowTests(unittest.TestCase):
    def _run(self, method, dispatch_out, check_outputs):
        dev = Mock()
        dev.serial = "TEST"
        dev.shell.side_effect = check_outputs
        r = Mock()
        with patch.object(cross, "_prepare"), \
                patch.object(cross.time, "sleep"), \
                patch.object(cross, "dispatch_location_event", return_value=dispatch_out), \
                patch.object(cross, "ensure_home_before_confirm"), \
                patch.object(cross.card_inject, "warm_demo_host") as warm:
            try:
                ok = cross._run_mock(dev, r, method, 5)
                return ok, None, warm
            except UiError as exc:
                return False, str(exc), warm
        return False, None, warm

    def test_missing_definition_raises_before_waiting(self):
        ok, msg, warm = self._run("mock_country", "Starting service: ok",
                                  ["Row: 0 result=0", "Row: 0 result=0"])
        self.assertFalse(ok)
        self.assertIn("filter by intentDefinition", msg)
        warm.assert_not_called()

    def test_definition_present_confirms_card(self):
        dev = Mock()
        dev.serial = "TEST"
        dev.shell.side_effect = ["Row: 0 result=1", "Row: 0 result=1"]
        r = Mock()
        r.confirm.return_value = True
        with patch.object(cross, "_prepare"), \
                patch.object(cross.time, "sleep"), \
                patch.object(cross, "dispatch_location_event", return_value="Starting service: ok"), \
                patch.object(cross, "ensure_home_before_confirm"):
            ok = cross._run_mock(dev, r, "mock_country", 5)
        self.assertTrue(ok)
        r.confirm.assert_called_once()

    def test_dispatch_error_warms_then_succeeds(self):
        dev = Mock()
        dev.serial = "TEST"
        dev.shell.side_effect = ["Row: 0 result=1", "Row: 0 result=1"]
        r = Mock()
        r.confirm.return_value = True
        with patch.object(cross, "_prepare"), \
                patch.object(cross.time, "sleep"), \
                patch.object(cross, "dispatch_location_event",
                           side_effect=["Error: app is in background", "Starting service: ok"]), \
                patch.object(cross, "ensure_home_before_confirm"), \
                patch.object(cross.card_inject, "warm_demo_host") as warm:
            ok = cross._run_mock(dev, r, "mock_country", 5)
        self.assertTrue(ok)
        warm.assert_called_once()
        self.assertEqual(dev.shell.call_count, 2)


if __name__ == "__main__":
    unittest.main()
