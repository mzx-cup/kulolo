import datetime as dt
import json
import re
from contextlib import nullcontext
import unittest
from unittest.mock import Mock, patch

import app.scenarios.scenario_flight as flight
import app.domain.trip_environment as trip_environment
import app.devices.sms_mock as sms_mock
from pathlib import Path
from types import SimpleNamespace
from app.devices.phone_ctl import UiError


class TripFrequencyTest(unittest.TestCase):
    def test_one_click_delay_restores_stale_device_day(self):
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        stale = today - dt.timedelta(days=80)
        runner = Mock()
        with patch.object(flight.fast_clock, "read_auto_time", return_value="0"), \
             patch.object(flight, "device_date", side_effect=[stale, today]), \
             patch.object(flight.fast_clock, "restore_auto_time", return_value={"ok": True}) as restore:
            flight._sync_default_delay_day(Mock(), runner, "", "query")
        restore.assert_called_once()
        self.assertIn(str(today), runner.log.call_args.args[0])

    def test_explicit_delay_date_keeps_device_clock(self):
        with patch.object(flight.fast_clock, "read_auto_time") as read_clock, \
             patch.object(flight.fast_clock, "restore_auto_time") as restore:
            flight._sync_default_delay_day(Mock(), Mock(), "2026-12-10", "query")
        read_clock.assert_not_called()
        restore.assert_not_called()

    def test_flight_sms_matches_x6765_route_before_date_extractor(self):
        # X6765 当前固件 classes13.dex / FlightExtractRules 的 route_flight 分支。
        pattern = (
            r"(?P<flightno>(?:[A-Z]{2}\s?\d{2,4}|\d[A-Z]\d{3,4})).*?"
            r"(?P<departure>(?=[A-Za-z\u4e00-\u9fa5()（）])[\u4e00-\u9fa5A-Za-z0-9()（）]+?)"
            r"\s*(?:-|→|至)\s*"
            r"(?P<arrival>(?=[A-Za-z\u4e00-\u9fa5()（）])[\u4e00-\u9fa5A-Za-z0-9()（）]+)"
            r".*?(?P<departdate>\d{4}[-年/]\d{1,2}[-月/]\d{1,2}日?)"
            r"\s+(?P<departtime>\d{1,2}:\d{2})"
        )
        body = flight._sms_body("MU9191", "上海虹桥", "T2", "北京大兴", "",
                                dt.datetime(2026, 12, 10, 15, 30))
        match = re.search(pattern, body)
        self.assertIsNotNone(match)
        self.assertEqual(match.groupdict(), dict(flightno="MU9191", departure="上海虹桥T2",
                                                 arrival="北京大兴", departdate="2026年12月10日",
                                                 departtime="15:30"))

    def test_flight_sms_date_survives_installed_firmware_extractor(self):
        # 从实机 17.00.00.122 的 struct_flight_cn_flight_date_time_route 提取。
        # 仅将 Java 命名组语法转换为 Python 语法，验证固件而非重复拼接逻辑。
        pattern = (
            r"(?:航班)?(?P<flightno>(?:[A-Z]{2,3}\s?\d{2,4}|\d[A-Z]\d{3,4}))"
            r"(?:\([^)]{0,40}\))?\s*[,，]\s*"
            r"(?P<departdate>(?:\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日?|"
            r"\d{1,2}\s*月\s*\d{1,2}\s*日?|\d{4}[-/]\d{1,2}[-/]\d{1,2}|"
            r"\d{2}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}|\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4}))"
            r"\s+(?P<departtime>\d{1,2}:\d{2}(?::\d{2})?)\s*[,，]\s*"
            r"(?P<departure>(?=[A-Za-z\u4e00-\u9fa5()（）])[\u4e00-\u9fa5A-Za-z0-9()（）]+?)"
            r"\s*(?:-|~|→|至|到(?!达))\s*"
            r"(?P<arrival>(?=[A-Za-z\u4e00-\u9fa5()（）])[\u4e00-\u9fa5A-Za-z0-9()（）]+?)"
            r"(?=\s*[,，。；;/]|航班|回程|去程|订单|$)"
        )
        for month in (1, 10, 11, 12):
            with self.subTest(month=month):
                body = flight._sms_body("FM9101", "上海虹桥", "T2", "北京大兴", "",
                                        dt.datetime(2026, month, 26, 18, 15))
                match = re.search(pattern, body)
                self.assertIsNotNone(match)
                self.assertEqual(match.groupdict(), dict(flightno="FM9101",
                    departdate=f"2026年{month}月26日", departtime="18:15",
                    departure="上海虹桥T2", arrival="北京大兴"))

    def test_stale_query_explains_missing_push_without_claiming_quota(self):
        hint = flight._sms_failure_hint("查询未采纳 Stale(source=QUERY)")
        self.assertIn("dataUpdateSource=QUERY", hint)
        self.assertIn("PUSH", hint)
        self.assertNotIn("频控耗尽", hint)
        self.assertIn("首次入库", flight._sms_failure_hint("source=PUSH"))

    def test_runner_ignores_old_retry_and_day_shift_and_keeps_clock_on_failure(self):
        from app.runtime import context, registry, runner
        session = context.Session("unit-flight")
        dev = Mock()
        dev.shell.return_value = "uid=0(root)"
        session.dev = dev
        session.prev_run.update(id="flight_reminder", ok=False)
        module = SimpleNamespace(run=Mock(side_effect=UiError("quota retained")))
        scenario = dict(registry.SCENARIOS_BY_ID["flight_reminder"], module=module)
        with patch.dict(registry.SCENARIOS_BY_ID, {"flight_reminder": scenario}), \
             patch.object(runner, "_session", return_value=session), \
             patch.object(runner, "_peek_session", return_value=session), \
             patch.object(runner, "get_device", return_value=dev), \
             patch.object(runner.freq_control, "advance") as advance, \
             patch.object(runner.freq_control, "apply_clear") as clear, \
             patch.object(runner.fast_clock, "restore_auto_time") as restore, \
             patch.object(runner.fast_clock, "read_auto_time", return_value="0"), \
             patch.object(runner.fast_clock, "read_clock_text", return_value="2026-11-26 12:16:00"), \
             patch.object(runner.scenario_power_outage, "restore_region_after_run"), \
             patch.object(runner, "_restore_locale_after_run"), \
             patch.object(runner.run_history, "record_run"), \
             patch.object(runner.traceback, "print_exc"):
            runner._run_scenario("unit-flight", "flight_reminder",
                               {"mode": "auto", "trigger_no": "9", "auto_retry": "1", "retry": "1"})
            module.run.assert_called_once()
            self.assertEqual(module.run.call_args.kwargs["mode"], "sms")
            advance.assert_not_called()
            clear.assert_not_called()
            restore.assert_not_called()
        self.assertIn("quota retained", session.run["error"])

    def test_environment_check_only_reads_current_environment(self):
        dev = Mock()
        for response, expected in (("cloud_environment_type=0", False), ("cloud_environment_type=1", True),
                                   ("SecurityException: Permission Denial", False)):
            dev.reset_mock()
            dev.shell.return_value = response
            self.assertEqual(trip_environment.uses_test_cloud(dev), expected)
            self.assertIn("--method getCloudEnv", dev.shell.call_args.args[0])
            self.assertEqual(dev.shell.call_count, 1)
            dev.tap_node.assert_not_called()

    def test_skill_failure_is_not_retried_with_builtin(self):
        dev, runner = Mock(), Mock()
        dev.serial = "test"
        dev.shell.side_effect = ["uid=0(root)", "Row: 0 _id=1", "No result found"]
        process = Mock(returncode=1, stdout=b"", stderr=b"failed")
        with patch.object(sms_mock, "skill_script", return_value=Path(__file__)), \
             patch.object(sms_mock.subprocess, "run", return_value=process), \
             patch.object(sms_mock, "_insert_sms_builtin") as builtin:
            with self.assertRaises(UiError):
                sms_mock.insert_sms(dev, runner, sender="95530", body="test", writer="skill")
            builtin.assert_not_called()

    def test_sms_policy_includes_legacy_auto(self):
        for sid in ("train_first_show", "train_change", "train_transfer_ride", "train_gate", "train_gate_change", "flight_reminder", "baggage_carousel"):
            self.assertTrue(trip_environment.preserves_sms_frequency(sid, {}))
            self.assertTrue(trip_environment.preserves_sms_frequency(sid, {"mode": "auto"}))
            self.assertFalse(trip_environment.preserves_sms_frequency(sid, {"mode": "mock"}))
        self.assertFalse(trip_environment.preserves_sms_frequency("navi_amap_widget", {}))

    def test_fans_pipeline_auto_enables_on_root_only(self):
        # 已经是 fans=1：一句 setprop 都不该发
        dev = Mock()
        dev.shell.return_value = "1"
        trip_environment.ensure_fans_pipeline(dev, Mock())
        self.assertEqual([c.args[0] for c in dev.shell.call_args_list], ["getprop persist.sys.fans.support"])

        # 空属性 + root：自动 setprop 并读回为 1
        dev = Mock()
        dev.shell.side_effect = ["", "uid=0(root) gid=0(root) context=u:r:su:s0", "", "1"]
        runner = Mock()
        self.assertTrue(trip_environment.ensure_fans_pipeline(dev, runner))
        cmds = [c.args[0] for c in dev.shell.call_args_list]
        self.assertIn("setprop persist.sys.fans.support 1", cmds)
        runner.log.assert_called_once()

        # 空属性 + 非 root：保留可解释的报错，且绝不假装成功
        dev = Mock()
        dev.shell.side_effect = ["", "uid=2000(shell) gid=2000(shell)"]
        with self.assertRaisesRegex(UiError, "root"):
            trip_environment.ensure_fans_pipeline(dev, Mock())
        self.assertFalse(any("setprop" in c.args[0] for c in dev.shell.call_args_list))

    def test_device_network_checks_connection_not_wifi_switch(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "Active default network: none"
        with self.assertRaisesRegex(UiError, "默认网络"):
            trip_environment.require_device_network(dev, runner)
        self.assertEqual(dev.shell.call_count, 1)
        # 出行固定正式云：不读设备云环境，直接按正式域名校验解析。
        dev.shell.side_effect = ["Active default network: 110", "ping: unknown host os-atomic.transsion-os.com"]
        with self.assertRaisesRegex(UiError, "解析"):
            trip_environment.require_device_network(dev, runner)
        self.assertIn("ping -c 1 -W 2 os-atomic.transsion-os.com", dev.shell.call_args_list[-1].args[0])
        dev.shell.side_effect = ["Active default network: 110", "PING nlb.example (8.222.247.159) 56(84) bytes\n100% packet loss"]
        trip_environment.require_device_network(dev, runner)  # ICMP 被拦不能误报 DNS 失败。
        dev.shell.side_effect = ["Active default network: 110", "PING nlb.example (8.222.247.159) 56(84) bytes"]
        trip_environment.require_device_network(dev, runner, test_cloud=True)
        self.assertIn("ping -c 1 -W 2 test-os-atomic.transsion-os.com", dev.shell.call_args_list[-1].args[0])

    def test_failed_legacy_auto_never_calls_mock(self):
        dev = Mock()
        dev.shell.return_value = "diagnostics"
        with patch.object(flight, "require_root"), \
             patch.object(flight, "is_fans_rom", return_value=True), \
             patch.object(flight, "fans_prop", return_value="1"), \
             patch.object(flight, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(flight.card_inject, "device_lang", return_value="zh"), \
             patch.object(trip_environment, "ensure_prod_cloud"), \
             patch.object(trip_environment, "require_device_network"), \
             patch("app.domain.flight_state.read_trips", return_value=[]), \
             patch("app.scenarios.scenario_flight_api.prepared_data", return_value=nullcontext(dict(
                 depart=dt.datetime(2026, 11, 26, 18, 15), row={}, query={"flightNo": "FM9101"}))), \
             patch.object(flight, "_run_real", return_value={"card_texts": ()}), \
             patch.object(flight, "_run_mock") as mock:
            with self.assertRaises(UiError):
                flight.run(dev, mode="auto", lead_hours=6)
            mock.assert_not_called()

    def test_cross_day_window_does_not_set_clock_or_write(self):
        dev, runner = Mock(), Mock()
        with patch.object(flight, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(flight, "set_system_datetime") as clock, \
             patch.object(flight, "insert_sms") as sms:
            with self.assertRaises(UiError):
                flight._run_real(dev, runner, lang="zh", target_day=dt.date(2026, 11, 26),
                                 depart_hour=18, depart_minute=15, lead_hours=24,
                                 flight_no="FM9101", from_city="上海虹桥", from_terminal="T2",
                                 to_city="北京大兴", to_terminal="", sender="95530", body=None,
                                 off_sec=70, wait_sec=60)
            clock.assert_not_called()
            sms.assert_not_called()

    def test_production_delay_result_keeps_card_hit_out_of_json(self):
        departure = dt.datetime(2026, 11, 26, 18, 15)
        plan = dict(depart=departure, effective_depart=departure + dt.timedelta(minutes=40),
                    row={}, query={"flightNo": "FM9101"}, business_simulation=False, server_restored=False)
        hit = object()
        real = dict(card_texts=("FM9101", "延误"), card_hit=hit, card_keyword="FM9101", path="sms")
        dev = Mock()
        dev.shell.return_value = ""
        with patch.object(flight, "require_root"), \
                patch.object(trip_environment, "ensure_fans_pipeline"), \
                patch.object(trip_environment, "ensure_prod_cloud"), \
                patch.object(trip_environment, "require_device_network") as network, \
                patch.object(flight, "device_date", return_value=departure.date()), \
                patch.object(flight.card_inject, "device_lang", return_value="zh"), \
                patch("app.domain.flight_state.read_trips", return_value=[]), \
                patch("app.scenarios.scenario_flight_api.prepared_data", return_value=nullcontext(plan)), \
                patch.object(flight, "_run_real", return_value=real):
            result = flight.run(dev, variant="delay")
            network.assert_called_once_with(dev, unittest.mock.ANY, test_cloud=False)
        self.assertTrue(json.loads(json.dumps(result))["ok"])
        self.assertEqual(result["card_keyword"], "FM9101")
        self.assertIn("正式环境航班数据", result["summary"])


if __name__ == "__main__":
    unittest.main()
