"""智能路况天气入口回归测试，不访问手机。"""
import datetime
import unittest
from unittest.mock import Mock, patch

import app.scenarios.scenario_smart_traffic as traffic


class WeatherAccessTests(unittest.TestCase):
    def test_preflight(self):
        dev, runner = Mock(), Mock()
        with patch.object(traffic, "ensure_installed", return_value="hash") as ensure:
            self.assertEqual(traffic.weather_access(dev, runner), "service")
            self.assertEqual(ensure.call_args.args, (dev, runner, "traffic"))

    def test_no_service(self):
        dev = Mock()
        with patch.object(traffic, "ensure_installed", side_effect=traffic.UiError("缺包")):
            with self.assertRaisesRegex(traffic.UiError, "缺包"):
                traffic.run_real(dev, Mock())
        dev.shell.assert_not_called()

    def simulate(self, reply, log):
        dev = Mock()
        dev.shell.side_effect = ["1797475746.507", reply] + [log] * 6
        with patch.object(traffic, "device_date", return_value=datetime.date(2026,12,17)), patch.object(traffic.time, "sleep"):
            day = traffic._simulate_weather(dev, 7)
        self.assertIn("--es target_date 2026-12-17 --ei abnormal_type 7", dev.shell.call_args_list[1].args[0])
        self.assertEqual(day, "2026-12-17")

    def test_signed_service(self):
        log = "TAB.RuleMockDebugBridge: simulate_weather_memory: date=2026-12-17 type=7 ok="
        self.simulate("Starting service", log + "true")
        with self.assertRaisesRegex(traffic.UiError, "天气快照为空"):
            self.simulate("Starting service", "WeatherMemorySimulator: empty weather json\n" + log + "false")
        with self.assertRaises(traffic.UiError):
            self.simulate("Starting service", log.replace("type=7", "type=70") + "true")

    def test_matching_weather(self):
        self.simulate("Starting service", "TAB.SmartTrafficWeatherJudge: today=2026-12-17 abnormalWeatherType=7 match=true")

    def test_no_false_positive(self):
        for reply, log in [
            ("Error: Not found; no service started.", ""),
            ("Starting service", "unknown action_type=simulate_weather_memory"),
            ("Starting service", "adbd: simulate_weather_memory target_date 2026-12-17 abnormal_type 7"),
            ("Starting service", "WeatherMemorySimulator: 2026-12-17 abnormal_type=70 success"),
            ("Starting service", "WeatherMemorySimulator: 2026-08-04 abnormal_type=7 success"),
        ]:
            with self.subTest(log=log), self.assertRaises(traffic.UiError):
                self.simulate(reply, log)


class TrafficQuotaTests(unittest.TestCase):
    read_quota = staticmethod(traffic._quota_used)
    def test_settings_and_old_favorites(self):
        from app.runtime import context
        sce = next(x for x in context._scenarios_json() if x["id"] == "smart_traffic")
        params = {p["key"]: p for p in sce["params"]}
        legacy = dict(trigger_no="3", auto_retry="1", retry_on_miss="1", quota_policy="today")
        self.assertFalse(params.keys() & legacy.keys())
        self.assertFalse(context._allowed_params(sce, legacy).keys() & legacy.keys())

    def test_latest_live_record(self):
        import struct
        entry = b"\x102026-12-17-10058"
        data = entry + b"\0" + entry + b"\1"
        raw = struct.pack("<I", len(data)) + data + entry + b"\0"
        with patch.object(traffic, "_run_as_cat", return_value=raw):
            self.assertTrue(self.read_quota(Mock(), datetime.date(2026,12,17)))
            self.assertIsNone(self.read_quota(Mock(), datetime.date(2026,12,18)))

    def test_same_rule_and_thread(self):
        log = ("12-17 11:17:09.123 100 200 I DayCountAbility: value=1 count=1\n"
               "12-17 11:17:09.124 100 200 I ruleId=10058 not match")
        self.assertTrue(traffic._quota_rejected(log))
        for bad in [log.replace("10058", "10104"), log.replace("count=1", "count=0"),
                    log.replace("200 I rule", "210 I rule")]:
            self.assertFalse(traffic._quota_rejected(bad))

    def setUp(self):
        self.enterContext(patch.object(traffic, "device_date", return_value=datetime.date(2026,12,31)))
        self.used = self.enterContext(patch.object(traffic, "_quota_used", return_value=None))
        self.day = self.enterContext(patch.object(traffic, "_run_day", return_value={}))

    def test_skip_to_next_year(self):
        self.used.side_effect = [True, None]
        result = traffic.run_real(Mock(), Mock(), access="service")
        self.assertEqual(result["shifted"], 1)
        self.assertEqual(self.day.call_args.args[2], datetime.date(2027,1,1))
        self.day.assert_called_once()

    def test_skip_consecutive_full_days(self):
        self.used.side_effect = [True] * 65 + [None]
        result = traffic.run_real(Mock(), Mock(), access="service")
        self.assertEqual(result["shifted"], 65)
        self.assertEqual(self.day.call_args.args[2], datetime.date(2027,3,6))
        self.day.assert_called_once()

    def test_manual_stop(self):
        runner = Mock()
        runner.check.side_effect = [None, None, None, traffic.UiError("用户结束")]
        self.used.return_value = True
        with self.assertRaisesRegex(traffic.UiError, "用户结束"):
            traffic.run_real(Mock(), runner, access="service")
        self.day.assert_not_called()

    def test_repeat_log_rejections_and_cached_days(self):
        self.used.side_effect = [True, None, None, True, None]
        self.day.side_effect = [traffic.TrafficQuotaFull("full"), traffic.TrafficQuotaFull("full"), {}]
        result = traffic.run_real(Mock(), Mock(), access="service")
        self.assertEqual(result["shifted"], 4)
        self.assertEqual([c.args[2].day for c in self.day.call_args_list], [1, 2, 4])

    def test_only_retry_explicit_quota(self):
        self.day.side_effect = [traffic.TrafficQuotaFull("full"), {}]
        self.assertTrue(traffic.run_real(Mock(), Mock(), access="service")["retried"])
        self.day.reset_mock()
        self.day.side_effect = traffic.UiError("天气快照为空")
        with self.assertRaisesRegex(traffic.UiError, "天气"):
            traffic.run_real(Mock(), Mock(), access="service")
        self.day.assert_called_once()


class WeatherRoutingTests(unittest.TestCase):
    def test_installed_memory_package_without_service(self):
        import app.devices.brain_packages as brain
        dev = Mock()
        with patch.object(brain, "_current", return_value=("base.apk", "debug")), \
             patch.dict(brain._cache, {"debug": {"traffic_memory"}}), \
             patch.object(traffic, "_writable_weather", return_value=True), \
             patch.object(brain, "candidates") as scan:
            self.assertEqual(traffic.weather_access(dev, Mock()), "mmkv")
            scan.assert_not_called()

    def test_service_first_when_both_supported(self):
        import app.devices.brain_packages as brain
        with patch.object(brain, "_current", return_value=("base.apk", "signed")), \
             patch.dict(brain._cache, {"signed": {"traffic", "traffic_memory"}}), \
             patch.object(brain, "_available", return_value=True), \
             patch.object(traffic, "_writable_weather") as probe:
            self.assertEqual(traffic.weather_access(Mock(), Mock()), "service")
            probe.assert_not_called()

    def test_memory_unavailable_scans(self):
        import app.devices.brain_packages as brain
        with patch.object(brain, "_current", return_value=("base.apk", "debug")), \
             patch.dict(brain._cache, {"debug": {"traffic_memory"}}), \
             patch.object(traffic, "_writable_weather", return_value=False), \
             patch.object(brain, "candidates", return_value=[]) as scan:
            with self.assertRaises(traffic.UiError):
                traffic.weather_access(Mock(), Mock())
            scan.assert_called_once()

    def test_preserve_forecast_and_check_crc(self):
        import struct, json, zlib
        target = datetime.date(2026,12,18)
        seed = b"seed"
        raw = struct.pack("<I", 4) + seed
        crc = struct.pack("<I", zlib.crc32(seed)) + bytes(28)
        weather = {"days": [{"date": target.isoformat(), "weatherName": "小雨",
                             "minTemperature": 5, "maxTemperature": 8}]}
        old = json.dumps({"extra": json.dumps({"weather": weather})}).encode()
        raw, crc = traffic._append_weather(raw, crc, old)
        for number, name in [(7,"暴雨"), (10,"大雨"), (12,"中雨"), (15,"雷雨")]:
            payload = traffic.weather_memory_payload(target, number, locale="zh-CN")
            traffic._use_forecast_temperatures(payload, raw, target)
            text = json.dumps(payload).encode()
            new, meta = traffic._append_weather(raw, crc, text)
            self.assertEqual(traffic._weather_records(new), [old, text])
            self.assertEqual(new[:4], meta[28:32])
            day = json.loads(payload["extra"])["weather"]["days"][0]
            self.assertEqual((day["weatherName"], day["minTemperature"], day["maxTemperature"]), (name, 5, 8))
            self.assertEqual(day["currentAbnormalWeather"]["abnormalWeatherType"], number)
        with self.assertRaises(traffic.UiError):
            traffic._append_weather(raw, bytes(32), text)

    def test_memory_path_keeps_alarms(self):
        dev, runner = Mock(), Mock()
        target = datetime.date(2026,12,18)
        dev.shell.return_value = "123"
        with patch.multiple(traffic, _ensure_network=Mock(), open_weather_app=Mock(),
                            set_system_datetime=Mock(), device_date=Mock(return_value=target),
                            weather_logs=Mock(return_value=["ok"]), inject_weather_memory=Mock(return_value="{}"),
                            memory_verdict=Mock(return_value=(True, ""))), \
             patch.object(traffic.time, "sleep"), \
             patch.object(traffic, "_arm_alarm_and_wait", return_value=("11:29", True, "智能路况")):
            result = traffic._run_day(dev, runner, target, 7, 20, 60, 11, 28, "mmkv")
            self.assertEqual(result["weather_source"], "mmkv_memory")
            self.assertNotIn("pm clear", str(dev.shell.call_args_list))
