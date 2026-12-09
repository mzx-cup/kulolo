import unittest
import datetime as dt
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch, Mock
from types import SimpleNamespace

import scenario_train_gate_api as api
from phone_ctl import UiError


class TrainGateApiTest(unittest.TestCase):
    def setUp(self):
        quota = patch("train_quota.prepare_run", return_value={})
        self.prepare_quota = quota.start()
        self.addCleanup(quota.stop)

    def test_cached_trip_enters_main_window_without_waiting_for_sms_refetch(self):
        response = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口12A12B"}]}}
        updated = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口14A14B"}]}}
        dev = Mock()
        dev.screenshot_png.return_value = b"test-png"
        counter = 0
        early = '1.00 parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":"12A12B"}'
        refreshed = early + "\n2.00 refreshTrainStatus:trainNo=G796 departTime=1795675200000"
        prior = early.replace('"gate":', '"sch_dep":"2026-11-26 14:40","gate":')
        observations = iter((prior, early, early, refreshed))
        def shell(cmd):
            nonlocal counter
            if "getCloudEnv" in cmd:
                return "Bundle[{cloud_environment_type=1}]"
            if "-v epoch" in cmd:
                return next(observations)
            if "grep 'TAB.TrainChinaUtils'" in cmd:
                counter += 1
                if counter == 1:
                    return "saveTrainData:has cache trainNo=G796 departTime=1795675200000"
                return 'parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":"12A12B"}'
            return ""
        dev.shell.side_effect = shell
        hit = SimpleNamespace(texts=("G796", "14A14B", "变更"), text="G796 14A14B 变更")
        waits = []
        with patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "require_device_network"), \
             patch.object(api, "ensure_write_sms"), patch.object(api, "_prepare"), \
             patch.object(api.card_inject, "resolve_channel"), patch.object(api, "dispatch") as dispatch, \
             patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(api, "set_system_datetime") as clock, patch.object(api, "insert_sms"), \
             patch.object(api, "post",
                          side_effect=[response, {"code": 0}, {"code": 0}, updated, updated]) as poster, \
             patch.object(api, "pause", side_effect=lambda _r, seconds: waits.append(seconds)), \
             patch.object(api.card_probe, "find_card_fast", return_value=hit):
            result = api.run(dev, train_no="G796", train_station="上海虹桥", new_gate="检票口14A14B")
        self.assertTrue(result["ok"])
        self.assertEqual([c.args[3:] for c in clock.call_args_list],
                         [(11, 37), (11, 40), (13, 9, 0), (13, 9, 35)])
        self.assertEqual(waits, [67, 32], "已确认缓存有原检票口，无需等待短信重新查询")
        self.assertTrue(all(not call.kwargs.get("production") for call in poster.call_args_list))
        self.assertEqual(dispatch.call_count, 2, "刷新阶段交给系统分钟广播")
        self.assertFalse(any("CLEAR_TRAIN" in str(c) for c in dev.shell.call_args_list))
        # 覆盖必须同时写 dep 与 ALL 两个缓存键，否则手机用另一个键时读不到新检票口。
        writes = [c.args[1] for c in poster.call_args_list if c.args[0] == "/internal/test-data/train"]
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0].get("status"), "dep")
        self.assertNotIn("status", writes[1])

    def test_production_cloud_is_restored_when_scenario_stops(self):
        dev = Mock(control={"stop": False})
        events = []
        startup = []
        nodes = {"rb_prod": SimpleNamespace(attrs={"checked": "true"}),
                 "rb_test": SimpleNamespace(attrs={"checked": "false"})}
        dev.wait_nodes.return_value = nodes
        dev.find.side_effect = lambda nodes, rid: nodes[rid]

        def select(node):
            if node is nodes["rb_prod"]:
                self.assertIsNone(dev.control)
            for option in nodes.values():
                option.attrs["checked"] = "true" if option is node else "false"

        def shell(cmd):
            if cmd == "pidof com.transsion.atomicbrain":
                return "1234"
            self.assertEqual(cmd, f"am start -W -n {api.card_inject.DEMO_HOST_ACTIVITY}")
            self.assertEqual(startup[0], "install")
            startup.append("debug")
            return "Status: ok"

        def stop_during_lookup(*args, **kwargs):
            self.assertEqual(nodes["rb_test"].attrs["checked"], "true")
            self.assertEqual(startup, ["install", "debug", "restart"])
            self.prepare_quota.assert_called_once()
            self.assertTrue(any(event.get("title") == "切换到测试环境" for event in events))
            dev.control["stop"] = True
            raise UiError("用户结束场景")

        dev.tap_node.side_effect = select
        dev.shell.side_effect = shell
        def prepare_quota(*args):
            self.assertEqual(nodes["rb_test"].attrs["checked"], "true")
            return {}

        self.prepare_quota.side_effect = prepare_quota
        with patch.object(api.card_inject, "ensure_demo_host", side_effect=lambda *_: startup.append("install")), \
             patch.object(api, "device_date", return_value=dt.date(2026, 12, 9)), \
             patch.object(api, "_prepare"), patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "require_device_network"), \
             patch.object(api, "restart_brain", side_effect=lambda *_a, **_kw: startup.append("restart")), \
             patch.object(api, "select_gate_trip", side_effect=stop_during_lookup), \
             patch.object(api, "cloud_environment_type",
                          side_effect=lambda _dev: int(nodes["rb_test"].attrs["checked"] == "true")):
            with self.assertRaisesRegex(UiError, "用户结束场景"):
                api.run(dev, emit=events.append, control=dev.control)
        self.assertEqual(nodes["rb_prod"].attrs["checked"], "true")
        self.assertEqual(dev.control, {"stop": True})
        self.assertEqual(startup, ["install", "debug", "restart", "debug", "restart"])

    def test_missing_simulator_is_copied_to_local_storage_before_install(self):
        with TemporaryDirectory() as share:
            source = Path(share) / "DemoHost.apk"
            with ZipFile(source, "w") as apk:
                apk.writestr("AndroidManifest.xml", b"fixture")
            installed = []

            def adb(dev, *args):
                self.assertEqual(args[:-1], ("install", "-r", "-t", "-d"))
                local = Path(args[-1])
                self.assertNotEqual(local, source)
                self.assertEqual(local.read_bytes(), source.read_bytes())
                installed.append(local)
                return 0, "Success"

            with patch.object(api.card_inject, "_pkg_installed", side_effect=[False, True]), \
                 patch.object(api.card_inject, "_find_demo_host_apk", return_value=str(source)), \
                 patch.object(api.card_inject, "_adb", side_effect=adb), \
                 patch("apk_share.package_of", return_value=api.card_inject.DEMO_HOST_PKG):
                api.card_inject.ensure_demo_host(Mock(), Mock())
            self.assertEqual(len(installed), 1)
            self.assertFalse(installed[0].exists())

    def test_production_client_rejects_override_without_making_request(self):
        with patch.object(api.urllib.request, "urlopen") as request:
            with self.assertRaises(UiError):
                api.post("/internal/test-data/train", {}, production=True)
        request.assert_not_called()

    def test_gate_read_and_trip_dropped_parse_device_logs(self):
        logs = "\n".join([
            'parseTrainStatus: data={"train_no":"G796","gate":"13A13B","shown_gate":"12A12B"}',
            "republishIfChanged:send trainNo=G796 gateChangeCard=true",
        ])
        self.assertEqual(api.gate_read(logs, "G796"), ("13A13B", "12A12B"))
        self.assertFalse(api.trip_dropped(logs, "G796"))
        dropped = "enforceDisplayWindows:cancel main outside window trainNo=G12"
        self.assertFalse(api.trip_dropped(dropped, "G796"))
        self.assertTrue(api.trip_dropped(dropped, "G12"))

    def test_changed_card_needs_trip_gate_and_chip(self):
        def hit(*texts):
            return SimpleNamespace(texts=texts, text=" / ".join(texts))
        self.assertTrue(api.is_changed_card(hit("G796", "13A13B", "变更"), "G796", "检票口13A13B"))
        self.assertFalse(api.is_changed_card(hit("G796", "13A13B", "检票口"), "G796", "13A13B"))
        self.assertFalse(api.is_changed_card(hit("G796", "12A12B", "变更"), "G796", "13A13B"))
        self.assertFalse(api.is_changed_card(hit("G12", "13A13B", "变更"), "G796", "13A13B"))

    def test_old_gate_from_before_override_does_not_count_as_a_refresh(self):
        response = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口12A12B"}]}}
        updated = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口14A14B"}]}}
        dev = Mock()
        dev.screenshot_png.return_value = b"test-png"
        def shell(cmd):
            if "getCloudEnv" in cmd:
                return "Bundle[{cloud_environment_type=1}]"
            if "TAB.TrainChinaUtils" in cmd:
                return ('parseTrainStatus: data={"train_no":"G796","gate":"12A12B",'
                        '"shown_gate":"12A12B"}')
            return ""
        dev.shell.side_effect = shell
        # 时钟必须递增：恒 0 会让 deadline 永远不到，轮询死循环。
        ticks = [0.0]
        def monotonic():
            ticks[0] += 1.0
            return ticks[0]
        with patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "require_device_network"), \
             patch.object(api, "ensure_write_sms"), patch.object(api, "_prepare"), \
             patch.object(api.card_inject, "resolve_channel"), patch.object(api, "dispatch"), \
             patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(api, "set_system_datetime") as clock, patch.object(api, "insert_sms"), \
             patch.object(api, "post",
                          side_effect=[response, {"code": 0}, {"code": 0}, updated, updated]), \
             patch.object(api, "pause"), \
             patch.object(api, "time", SimpleNamespace(monotonic=monotonic, sleep=lambda _s: None)), \
             patch.object(api.card_probe, "find_card_fast", return_value=None):
            with self.assertRaisesRegex(UiError, "没有观察到手机重新查询 G796"):
                api.run(dev, train_no="G796", train_station="上海虹桥", new_gate="检票口14A14B")
        self.assertEqual([c.args[3:] for c in clock.call_args_list[-3:]],
                         [(13, 9, 0), (13, 9, 35), (13, 24, 50)])

    def test_departure_must_match_requested_date(self):
        response = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40"}]}}
        _, depart = api.select_train(response, "G796", "2026-11-26")
        self.assertEqual(depart.hour, 14)
        with self.assertRaises(UiError):
            api.select_train(response, "G796", "2026-11-27")

    def test_city_pair_picks_trip_that_has_old_gate(self):
        rows = [
            {"no": "G1", "from_station": "重庆北", "to_station": "成都东", "dep_t": "07:00", "arr_t": "08:30"},
            {"no": "G2", "from_station": "重庆西", "to_station": "成都东", "dep_t": "09:00", "arr_t": "10:30"},
            {"no": "G3", "from_station": "重庆东", "to_station": "成都东", "dep_t": "11:00", "arr_t": "12:30"},
        ]
        plans = {
            "G1": {"data": {"status": "SUCCESS", "trains": [
                {"train": "G1", "schDeptime": "2026-12-02 07:00", "ticketChecker": ""}]}},
            "G2": {"data": {"status": "SUCCESS", "trains": [
                {"train": "G2", "schDeptime": "2026-12-02 09:00", "ticketChecker": "检票口12A12B"}]}},
            "G3": {"data": {"status": "SUCCESS", "trains": [
                {"train": "G3", "schDeptime": "2026-12-02 11:00", "ticketChecker": "检票口13A13B"}]}},
        }
        runner = Mock()
        with patch.object(api, "post", side_effect=lambda _p, body: plans[body["trainNumber"]]):
            trip = api._pick_gate_trip(rows, dt.date(2026, 12, 2), runner)
        self.assertEqual(trip.query["trainNumber"], "G2", "没有原检票口的车次不能用来验证变更")
        self.assertEqual(trip.depart.hour, 9)

    def test_city_pair_reports_when_nothing_usable(self):
        rows = [{"no": "G1", "from_station": "重庆北", "to_station": "成都东",
                 "dep_t": "07:00", "arr_t": "08:30"}]
        empty = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G1", "schDeptime": "2026-12-02 07:00", "ticketChecker": ""}]}}
        runner = Mock()
        with patch.object(api, "post", return_value=empty):
            self.assertIsNone(api._pick_gate_trip(rows, dt.date(2026, 12, 2), runner))

    def test_blank_inputs_search_other_regions_until_a_published_gate_is_found(self):
        day = dt.date(2026, 12, 3)
        plan = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G2", "schDeptime": f"{day} 10:00", "ticketChecker": "检票口4A"}]}}
        shanghai = [{"no": "G1", "from_station": "上海虹桥", "dep_t": "09:00"}]
        other = [{"no": "G2", "from_station": "真实出发站", "dep_t": "10:00"}]
        unpublished = {"data": {"status": "SUCCESS", "trains": [
            {"train": "G1", "schDeptime": f"{day} 09:00", "ticketChecker": "检票口待定"}]}}
        with patch.object(api.train_routes, "SHANGHAI_ROUTES", (("上海", "杭州"),)), \
             patch.object(api.train_routes, "NATIONAL_ROUTES", (("重庆北", "成都东"),)), \
             patch.object(api.train_routes, "search", side_effect=[shanghai, other]) as route_search, \
             patch.object(api, "post", side_effect=[unpublished, plan]) as post:
            trip = api.select_gate_trip(day, Mock())
        self.assertEqual([call.args[1:] for call in route_search.call_args_list],
                         [("上海", "杭州"), ("重庆北", "成都东")])
        self.assertEqual(trip.query["trainStation"], "真实出发站")
        self.assertEqual(trip.gate, "检票口4A")
        self.assertEqual(post.call_count, 2)

    def test_running_without_an_eligible_trip_does_not_write_sms(self):
        with patch.object(api, "device_date", return_value=dt.date(2026, 12, 3)), \
             patch.object(api, "_prepare"), patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "ensure_fans_pipeline"), patch.object(api, "require_device_network"), \
             patch.object(api.train_routes, "NATIONAL_ROUTES", (("甲", "乙"),)), \
             patch.object(api.train_routes, "search", return_value=[]), \
             patch.object(api, "set_system_datetime") as clock, patch.object(api, "insert_sms") as sms:
            with self.assertRaisesRegex(UiError, "已公布原检票口"):
                api.run(Mock())
        clock.assert_not_called()
        sms.assert_not_called()

    def test_main_card_read_recognises_ready_sent_and_delay(self):
        ready = 'parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":"12A12B"}'
        self.assertEqual(api.main_card_read(ready, "G796")[0], "ready")
        sent = "checkTrain:replayMain sent trainNo=G796 departTime=1795675200000"
        self.assertEqual(api.main_card_read(sent, "G796")[0], "sent")
        withdrew = ("maybeWithdrawMainCardForDelay:trainNo=G796 departTime=1795675200000 "
                    "hadActiveMainCard=true")
        self.assertEqual(api.main_card_read(withdrew, "G796")[0], "delay")
        self.assertEqual(api.main_card_read("checkTrain:replayDelay trainNo=D2208", "G796")[0],
                         "none", "别的车次的晚点日志不能算本车")
        # hadActiveMainCard=false 是「本来就没卡」，不是撤回，不能当晚点证据。
        self.assertEqual(api.main_card_read(
            "maybeWithdrawMainCardForDelay:trainNo=G796 departTime=1 hadActiveMainCard=false",
            "G796")[0], "none")
        self.assertEqual(api.main_card_read(ready + "\n" + withdrew.replace(
            "hadActiveMainCard", "hadActiveMain"), "G796")[0], "delay")
        self.assertEqual(api.main_card_read(sent.replace("G796", "G7960"), "G796")[0], "none")

    def test_main_card_wait_accepts_late_visible_original_gate(self):
        dev = Mock()
        dev.shell.return_value = "checkTrain:replayMain sent trainNo=G796 departTime=1"
        runner = Mock()
        hit = SimpleNamespace(texts=("G796", "12A12B", "检票口"), text="12A12B")
        elapsed = [0.0]

        def sleep(seconds):
            elapsed[0] += seconds

        def probe(*args, **kwargs):
            return hit if elapsed[0] >= 125 else None

        fake_time = SimpleNamespace(monotonic=lambda: elapsed[0], sleep=sleep)
        with patch.object(api, "time", fake_time), \
             patch.object(api.card_probe, "find_card_fast", side_effect=probe):
            api.wait_for_main_card(dev, runner, "G796", "检票口12A12B", 60)
        self.assertGreaterEqual(elapsed[0], 125)
        runner.ok.assert_called_once()

    def test_missing_initial_gate_never_enters_main_window_or_writes_to_server(self):
        depart = dt.datetime(2026, 12, 9, 8)
        query = {"trainNumber": "G245", "trainStation": "上海虹桥"}
        trip = api.GateTrip(query, {}, depart, "检票口4A4B")
        dev = Mock()
        # 同车次前一天的记录不能给本轮无检票口的缓存当基线。
        dev.shell.side_effect = lambda cmd: (
            'parseTrainStatus: data={"train_no":"G245","sch_dep":"2026-12-08 08:00","gate":"4A4B"}'
            if "-v epoch" in cmd else "saveTrainData:has cache trainNo=G245 departTime=1796774400000")
        elapsed = [0.0]

        def sleep(seconds):
            elapsed[0] += seconds

        with patch.object(api, "device_date", return_value=depart.date()), \
             patch.object(api, "select_gate_trip", return_value=trip), \
             patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "require_device_network"), patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "ensure_write_sms"), patch.object(api, "_prepare"), \
             patch.object(api.card_inject, "resolve_channel"), patch.object(api, "_clear_stale_trip"), \
             patch.object(api, "set_system_datetime") as clock, patch.object(api, "insert_sms"), \
             patch.object(api, "dispatch"), patch.object(api, "post") as post, \
             patch.object(api, "time", SimpleNamespace(monotonic=lambda: elapsed[0], sleep=sleep)):
            with self.assertRaisesRegex(UiError, "主卡触发前未确认原检票口 4A4B"):
                api.run(dev, train_no="G245", train_station="上海虹桥")
        self.assertEqual([call.args[3:] for call in clock.call_args_list], [(4, 57)])
        post.assert_not_called()

    def test_cached_trip_with_matching_prior_gate_can_enter_main_window(self):
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "saveTrainData:has cache trainNo=G245 departTime=1796774400000"
        api._wait_for_initial_gate(dev, runner, "G245", dt.datetime(2026, 12, 9, 8), "检票口4A4B", "4A4B")
        runner.ok.assert_called_once()

    def test_delayed_trip_is_skipped_when_picking_a_gate_change_trip(self):
        rows = [
            {"no": "D2208", "from_station": "重庆北", "to_station": "成都东", "dep_t": "10:08"},
            {"no": "G2", "from_station": "重庆北", "to_station": "成都东", "dep_t": "11:00"},
        ]
        plans = {
            "D2208": {"data": {"status": "SUCCESS", "trains": [
                {"train": "D2208", "schDeptime": "2026-12-02 10:08",
                 "estDeptime": "2026-12-02 10:17", "ticketChecker": "检票口2B3B"}]}},
            "G2": {"data": {"status": "SUCCESS", "trains": [
                {"train": "G2", "schDeptime": "2026-12-02 11:00",
                 "estDeptime": "2026-12-02 11:00", "ticketChecker": "检票口12A12B"}]}},
        }
        logs = []
        runner = Mock()
        runner.log.side_effect = logs.append
        with patch.object(api, "post", side_effect=lambda _p, body: plans[body["trainNumber"]]):
            trip = api._pick_gate_trip(rows, dt.date(2026, 12, 2), runner)
        self.assertEqual(trip.query["trainNumber"], "G2", "晚点车次会撤回主卡，建不出常态卡，不能选")
        self.assertEqual(trip.depart.hour, 11)
        self.assertTrue(any("晚点" in message for message in logs))

    def test_delayed_manual_trip_stops_before_server_write(self):
        response = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "D2208", "schDeptime": "2026-12-02 10:08",
             "estDeptime": "2026-12-02 10:17", "ticketChecker": "检票口2B3B"}]}}
        dev = Mock()
        with patch.object(api, "_prepare"), patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "require_device_network"), \
             patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "device_date", return_value=dt.date(2026, 12, 2)), \
             patch.object(api, "post", return_value=response) as poster:
            with self.assertRaisesRegex(UiError, "晚点"):
                api.run(dev, train_no="D2208", train_station="重庆北")
        self.assertEqual([c.args[0] for c in poster.call_args_list], ["/api/train/status"],
                         "晚点判定必须发生在改服务端之前")

    def test_main_card_sent_counts_as_established_until_shown_gate_arrives(self):
        response = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口12A12B"}]}}
        updated = {"code": 0, "data": {"status": "SUCCESS", "trains": [
            {"train": "G796", "schDeptime": "2026-11-26 14:40", "ticketChecker": "检票口14A14B"}]}}
        dev = Mock()
        dev.screenshot_png.return_value = b"test-png"
        calls = {"n": 0, "sent": 0}
        def shell(cmd):
            if "getCloudEnv" in cmd:
                return "Bundle[{cloud_environment_type=1}]"
            if "-v epoch" in cmd:
                return ""
            if "TAB.TrainChinaUtils" in cmd:
                calls["n"] += 1
                if calls["n"] == 1:
                    return 'parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":""}'
                if calls["sent"] < 2:
                    calls["sent"] += 1
                    return "checkTrain:replayMain sent trainNo=G796 departTime=1795675200000"
                return 'parseTrainStatus: data={"train_no":"G796","gate":"12A12B","shown_gate":"12A12B"}'
            return ""
        dev.shell.side_effect = shell
        hit = SimpleNamespace(texts=("G796", "14A14B", "变更"), text="G796 14A14B 变更")
        with patch.object(api, "_gate_test_cloud", return_value=nullcontext()), \
             patch.object(api, "require_device_network"), \
             patch.object(api, "ensure_write_sms"), patch.object(api, "_prepare"), \
             patch.object(api.card_inject, "resolve_channel"), patch.object(api, "dispatch"), \
             patch.object(api, "ensure_fans_pipeline"), \
             patch.object(api, "device_date", return_value=dt.date(2026, 11, 26)), \
             patch.object(api, "set_system_datetime"), patch.object(api, "insert_sms"), \
             patch.object(api, "post",
                          side_effect=[response, {"code": 0}, {"code": 0}, updated, updated]), \
             patch.object(api, "pause"), \
             patch.object(api.card_probe, "find_card_fast", return_value=hit):
            result = api.run(dev, train_no="G796", train_station="上海虹桥", new_gate="检票口14A14B")
        self.assertTrue(result["ok"], "主卡已下发就不该再报「常态卡尚未建立」")

    def test_business_error_is_not_http_success(self):
        with patch.object(api.urllib.request, "urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = b'{"code":403,"message":"denied"}'
            with self.assertRaises(UiError):
                api.post("/api/train/status", {})


if __name__ == "__main__":
    unittest.main()
