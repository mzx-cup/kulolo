import copy
import datetime as dt
import json
import ssl
import tempfile
import unittest
from contextlib import nullcontext
from concurrent.futures import Future
from http.client import RemoteDisconnected
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

import app.scenarios.scenario_flight_api as api
import app.scenarios.scenario_transfer_ride as transfer
from app.devices.phone_ctl import UiError


def original():
    return {"code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY",
        "flights": [{"FlightNo": "FM9101", "FlightDeptimePlanDate": "2026-11-26 18:15:00",
                     "FlightArrtimePlanDate": "2026-11-26 20:30:00", "FlightState": "起飞",
                     "FlightDeptimeDate": "2026-11-26 18:27:39", "FlightDepAirport": "上海虹桥"}]}}


class FlightApiTest(unittest.TestCase):
    def test_flight_query_retries_disconnect_and_ssl_eof(self):
        response = BytesIO(b'{"code": 0, "data": {}}')
        with patch.object(api.urllib.request, "urlopen",
                          side_effect=[RemoteDisconnected("no response"), URLError(ssl.SSLEOFError()), response]) as open_url, \
             patch.object(api.time, "sleep") as sleep:
            self.assertEqual(api.post("/api/flight/detail", {"flightNo": "CA1502"}, production=True)["code"], 0)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 1.0])
        self.assertEqual(open_url.call_count, 3)

    def test_flight_override_does_not_retry_ambiguous_disconnect(self):
        with patch.object(api.urllib.request, "urlopen", side_effect=RemoteDisconnected("no response")) as open_url:
            with self.assertRaisesRegex(UiError, "no response"):
                api.post("/internal/test-data/flight", {})
        open_url.assert_called_once()

    def setUp(self):
        provider = patch.object(api.flight_routes, "live_candidates", return_value=[])
        self.live_search = provider.start()
        self.addCleanup(provider.stop)

    def args(self):
        return dict(day=dt.date(2026, 11, 26), number="FM9101", source="query", lead_hours=6, manual={})

    def test_cancelled_flight_is_skipped_for_next_candidate(self):
        cancelled = {"code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY", "flights": [
            {"FlightNo": "FM9101", "FlightDeptimePlanDate": "2026-11-26 18:15:00",
             "FlightArrtimePlanDate": "2026-11-26 20:30:00", "FlightState": "提前取消",
             "FlightCancelTime": None}]}}
        flying = {"code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY", "flights": [
            {"FlightNo": "MU5137", "FlightDeptimePlanDate": "2026-11-26 09:25:00",
             "FlightArrtimePlanDate": "2026-11-26 11:50:00", "FlightState": "到达",
             "BaggageID": "34"}]}}
        def post(path, body, *, production=False):
            return cancelled if body.get("flightNo") == "FM9101" else flying
        shanghai = [("上海", "重庆")]
        rows = [{"no": "FM9101", "dep_t": "18:15"}, {"no": "MU5137", "dep_t": "09:25"}]
        with patch.object(api.flight_routes, "route_groups", return_value=[("上海出发", shanghai)]), \
                patch.object(api.flight_routes, "candidates", return_value=rows), \
                patch.object(api, "post", side_effect=post) as poster:
            plan = api.prepare(**dict(self.args(), number=""))
        self.assertEqual(plan["query"]["flightNo"], "MU5137")
        self.assertTrue(any("已取消" in item for item in plan["skipped"]))
        self.assertTrue(len(poster.call_args_list) >= 2)

    def test_blank_route_tries_guangzhou_before_exhausting_shanghai(self):
        def search(start, end):
            number = {"上海": "FM9101", "广州": "CZ3101"}[start]
            return [{"no": number, "dep_t": "18:15"}]

        def post(_path, query, *, production=False):
            response = original()
            row = response["data"]["flights"][0]
            row["FlightNo"] = query["flightNo"]
            if row["FlightNo"] == "FM9101":
                return {"code": 0, "data": {"status": "FAILED", "message": "航班数据源暂不可用"}}
            else:
                row.update(FlightDepAirport="广州白云", FlightArrAirport="重庆江北")
            return response

        groups = [("上海出发", [("上海", "杭州"), ("上海", "北京")]), ("全国其他城市出发", [("广州", "重庆")])]
        local = Mock(side_effect=search)
        with patch.object(api.flight_routes, "route_groups", return_value=groups), \
                patch.object(api.flight_routes, "candidates", local), \
                patch.object(api, "post", side_effect=post):
            plan = api.prepare(**dict(self.args(), number=""))
        self.assertEqual(plan["dep_city"], "广州")
        self.assertEqual(plan["arr_city"], "重庆")
        self.assertEqual([call.args for call in local.call_args_list[:2]], [("上海", "杭州"), ("广州", "重庆")])

    def test_preferred_shanghai_route_yields_before_fetching_other_routes(self):
        local = Mock(return_value=[{"no": "FM9101", "dep_t": "18:15"}])
        shanghai = [("上海", "广州"), ("上海", "重庆")]
        national = [("成都", "深圳")]
        groups = [("上海出发", shanghai), ("全国其他城市出发", national)]
        with patch.object(api.flight_routes, "route_groups", return_value=groups), \
                patch.object(api.flight_routes, "candidates", local), \
                patch.object(api, "post", return_value=original()):
            api.prepare(**dict(self.args(), number=""))
        local.assert_called_once_with("上海", "广州")

    def test_schedule_candidates_mix_with_local_and_deduplicate(self):
        self.live_search.side_effect = lambda start, end: (
            [{"no": "MU5127"}] if start == "上海" else [])
        local = [("FM9101", "上海", "北京"), ("CZ3165", "广州", "北京"), ("MU5127", "上海", "北京")]
        self.assertEqual(list(api._with_public_schedules(iter(local), None)), [local[0], local[2], local[1]])

    def test_production_outage_is_not_no_flights(self):
        failure = {"code": 0, "data": {"status": "FAILED", "message": "航班数据源暂不可用"}}
        with patch.object(api, "post", return_value=failure), self.assertRaisesRegex(UiError, "正式云.*数据源暂不可用"):
            api.prepare(**self.args(), production=True)

    def test_public_schedule_parser_keeps_nonstop_flights(self):
        raw = """
            <p class="flight-no single-row-txt">9C8995</p>
            <p test-item='flightSchedule_deptime'>16:35</p>
            <p class="txt-direct">Nonstop</p>
            <p test-item='flightSchedule_arrtime'>19:25</p>
            <p class="flight-no single-row-txt">MU5421</p>
            <p test-item='flightSchedule_deptime'>07:55</p>
            <p class="txt-direct">1 stop</p>
            <p test-item='flightSchedule_arrtime'>10:55</p>
        """
        self.assertEqual(api.flight_routes._parse_schedule(raw), [
            {"no": "9C8995", "dep_t": "16:35", "arr_t": "19:25"},
        ])

    def test_city_pair_without_flights_is_refused_not_silently_defaulted(self):
        # 用户填了「重庆→成都」这种没有航班的城市对时，绝不能偷偷飞回上海→北京，
        # 否则卡面城市对跟他填的完全不符。应直接给出可操作错误。
        with patch.object(api, "post", return_value=original()) as poster:
            with self.assertRaisesRegex(UiError, "没有真实航班"):
                api.prepare(**dict(self.args(), number="", dep_city="重庆", arr_city="成都"))
        self.assertEqual(poster.call_args_list, [])

    def test_city_pair_prefers_candidates_from_offline_table(self):
        rows = [{"no": "CZ2003", "dep_t": "14:20", "arr_t": "16:50"}]
        with patch.object(api.flight_routes, "candidates", return_value=rows), \
                patch.object(api, "last_flight", return_value=""), \
                patch.object(api, "post", return_value={
                    "code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY", "flights": [
                        {"FlightNo": "CZ2003", "FlightDeptimePlanDate": "2026-11-26 14:20:00",
                         "FlightArrtimePlanDate": "2026-11-26 16:50:00", "FlightState": "计划"}]}}) as poster:
            plan = api.prepare(**dict(self.args(), number="", dep_city="重庆", arr_city="北京"))
        self.assertEqual(plan["query"]["flightNo"], "CZ2003")
        self.assertEqual(poster.call_args_list[0].args[1]["flightNo"], "CZ2003")

    def test_remembered_flight_is_tried_first_then_cancelled_switches(self):
        rows = [{"no": "CA1532", "dep_t": "14:00", "arr_t": "16:25"},
                {"no": "MU5137", "dep_t": "09:25", "arr_t": "11:50"}]
        cancelled = {"code": 0, "data": {"status": "SUCCESS", "flights": [
            {"FlightNo": "CA1532", "FlightDeptimePlanDate": "2026-11-26 14:00:00",
             "FlightArrtimePlanDate": "2026-11-26 16:25:00", "FlightState": "提前取消"}]}}
        flying = {"code": 0, "data": {"status": "SUCCESS", "flights": [
            {"FlightNo": "MU5137", "FlightDeptimePlanDate": "2026-11-26 09:25:00",
             "FlightArrtimePlanDate": "2026-11-26 11:50:00", "FlightState": "计划"}]}}
        def post(path, body, *, production=False):
            return cancelled if body.get("flightNo") == "CA1532" else flying
        with patch.object(api.flight_routes, "candidates", return_value=rows), \
                patch.object(api, "last_flight", return_value="CA1532"), \
                patch.object(api, "post", side_effect=post) as poster:
            plan = api.prepare(**dict(self.args(), number="", dep_city="上海", arr_city="北京"))
        self.assertEqual(plan["query"]["flightNo"], "MU5137")
        self.assertEqual(poster.call_args_list[0].args[1]["flightNo"], "CA1532")

    def test_all_candidates_cancelled_reports_actionable_error(self):
        empty = {"code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY",
                                     "flights": [{"FlightNo": "X", "FlightState": "提前取消",
                                                  "FlightDeptimePlanDate": "2026-11-26 00:00:00"}]}}
        def post(path, body, *, production=False):
            item = copy.deepcopy(empty)
            item["data"]["flights"][0]["FlightNo"] = body.get("flightNo", "X")
            return item
        with patch.object(api, "post", side_effect=post):
            with self.assertRaisesRegex(UiError, "手动填写测试行程"):
                api.prepare(**dict(self.args(), number=""))

    def test_query_uses_real_plan_and_does_not_mutate_snapshot(self):
        response = original()
        with patch.object(api, "post", return_value=response):
            plan = api.prepare(**self.args())
        self.assertEqual(plan["depart"].hour, 18)
        self.assertEqual(plan["depart"].minute, 15)
        self.assertEqual(plan["row"]["FlightState"], "计划")
        self.assertEqual(plan["row"]["FlightDeptimeDate"], "")
        self.assertEqual(response, original())

    def test_cross_day_rejected_before_server_write(self):
        with patch.object(api, "post", return_value=original()) as post:
            with self.assertRaises(UiError):
                api.prepare(**dict(self.args(), lead_hours=24))
            self.assertEqual({c.args[0] for c in post.call_args_list}, {"/api/flight/detail"})

    def test_manual_fields_override_query_fields(self):
        manual = dict(depart_hour=17, depart_minute=0, arrive_hour=19, arrive_minute=0,
                      from_city="杭州萧山", to_city="北京大兴", from_code="HGH", to_code="PKX",
                      from_terminal="T3", to_terminal="", checkin_table="G01-G14")
        with patch.object(api, "post", return_value=original()):
            plan = api.prepare(**dict(self.args(), source="manual", manual=manual))
        self.assertEqual(plan["row"]["FlightDepcode"], "HGH")
        self.assertEqual(plan["row"]["FlightDeptimePlanDate"], "2026-11-26 17:00:00")
        self.assertEqual(plan["row"]["CheckinTable"], "G01-G14")

    def test_baggage_requires_real_belt_and_same_day_arrival(self):
        response = original()
        with patch.object(api, "post", return_value=response):
            with self.assertRaisesRegex(UiError, "转盘号"):
                api.prepare(**self.args(), phase="baggage")
        response["data"]["flights"][0]["BaggageID"] = "33"
        with patch.object(api, "post", return_value=response):
            plan = api.prepare(**self.args(), phase="baggage")
        self.assertEqual(plan["row"]["BaggageID"], "33")
        self.assertEqual(plan["row"]["FlightState"], "计划")

    def test_delay_keeps_plan_but_adds_estimated_times(self):
        with patch.object(api, "post", return_value=original()):
            plan = api.prepare(**self.args(), phase="delay", delay_minutes=60)
        self.assertEqual(plan["row"]["FlightState"], "延误")
        self.assertEqual(plan["row"]["FlightDeptimePlanDate"], "2026-11-26 18:15:00")
        self.assertEqual(plan["row"]["FlightDeptimeReadyDate"], "2026-11-26 19:15:00")

    def test_explicit_late_trip_rejected_before_test_server_write(self):
        created = dt.datetime(2026, 11, 26, 12, 32, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        records = [dict(id="FM9101_2026-11-26", createdAt=int(created.timestamp()*1000))]
        with patch.object(api, "post", return_value=original()) as post:
            with self.assertRaisesRegex(UiError, "首次入库"):
                api.prepare(**self.args(), records=records)
            self.assertEqual({c.args[0] for c in post.call_args_list}, {"/api/flight/detail"})

    def test_prepared_data_always_reads_production_even_on_test_cloud(self):
        """航班已统一按正式环境触发：设备云环境只影响手机侧，不写测试覆盖、不做恢复事务。"""
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "cloud_environment_type=1"
        with patch.object(api, "post", return_value=original()) as post, \
                patch.object(api, "remember_flight"):
            with api.prepared_data(dev, runner, **self.args()) as plan:
                self.assertFalse(plan["business_simulation"])
                self.assertFalse(plan["server_restored"])
        self.assertEqual([(c.args[0], c.kwargs) for c in post.call_args_list],
                         [("/api/flight/detail", {"production": True})])

    def test_stopping_after_yield_neither_writes_nor_restores(self):
        dev, runner = Mock(), Mock()
        with patch.object(api, "post", return_value=original()) as post, \
                patch.object(api, "remember_flight") as remember:
            with self.assertRaisesRegex(UiError, "stopped / quota retained"):
                with api.prepared_data(dev, runner, **self.args()):
                    raise UiError("stopped / quota retained")
        self.assertEqual([c.args[0] for c in post.call_args_list], ["/api/flight/detail"])
        remember.assert_not_called()

    @staticmethod
    def stateful(detail_map):
        """模拟服务端的 flight 业务存储：写进去的数据再读就是刚写的。"""
        current = {}
        def post(path, body, *, production=False):
            number = body.get("flightNo")
            if path == "/api/flight/detail":
                return copy.deepcopy(current.get(number) or detail_map.get(number)
                                       or {"code": 0, "data": {"status": "SUCCESS", "flights": []}})
            current[number] = copy.deepcopy(body)
            return {"code": 0}
        return post

    def test_remembered_flight_survives_cancel_and_records_auto_pick(self):
        """上次那班被取消 → 这次自动换班并记下新班次；下次优先试新班次。"""
        rows = [{"no": "CA1532", "dep_t": "14:00", "arr_t": "16:25"},
                {"no": "MU5137", "dep_t": "09:25", "arr_t": "11:50"}]
        cancelled = {"code": 0, "data": {"status": "SUCCESS", "flights": [
            {"FlightNo": "CA1532", "FlightDeptimePlanDate": "2026-11-26 14:00:00",
             "FlightArrtimePlanDate": "2026-11-26 16:25:00", "FlightState": "提前取消"}]}}
        flying = {"code": 0, "data": {"status": "SUCCESS", "flights": [
            {"FlightNo": "MU5137", "FlightDeptimePlanDate": "2026-11-26 09:25:00",
             "FlightArrtimePlanDate": "2026-11-26 11:50:00", "FlightState": "计划"}]}}
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "cloud_environment_type=1"
        args = dict(self.args(), number="", dep_city="上海", arr_city="北京")
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(api, "state_dir", return_value=Path(tmp)), \
                patch.object(api.flight_routes, "candidates", return_value=rows), \
                patch.object(api, "post", side_effect=self.stateful(
                    {"CA1532": cancelled, "MU5137": flying})):
            api.remember_flight("上海", "北京", "CA1532")
            self.assertEqual(api.last_flight("上海", "北京"), "CA1532")
            with api.prepared_data(dev, runner, **args) as plan:
                self.assertEqual(plan["query"]["flightNo"], "MU5137")
            # yield 之后才记：只有真出卡才把新班次写成下次首选。
            self.assertEqual(api.last_flight("上海", "北京"), "MU5137")

    def test_manual_flight_is_not_remembered(self):
        """正式环境只接受真实航班数据，手填行程会被拒绝且不写首选记录。"""
        dev, runner = Mock(), Mock()
        args = dict(self.args(), source="manual", number="MU5137", manual=dict(
            depart_hour=18, depart_minute=15, arrive_hour=20, arrive_minute=30,
            from_city="上海虹桥", from_code="SHA", from_terminal="T2",
            to_city="北京大兴", to_code="PKX", to_terminal="", checkin_table="C03-D07"))
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(api, "state_dir", return_value=Path(tmp)), \
                patch.object(api, "post") as post:
            with self.assertRaisesRegex(UiError, "正式环境按实际航班数据触发"):
                with api.prepared_data(dev, runner, **args):
                    pass
            self.assertEqual(api.last_flight("上海", "北京"), "")
        post.assert_not_called()

    def test_production_environment_never_writes(self):
        dev = Mock()
        dev.shell.return_value = "cloud_environment_type=0"
        current = original()
        with patch.object(api, "post", return_value=current) as post, patch.object(api, "remember_flight"):
            with api.prepared_data(dev, Mock(), **self.args()) as plan:
                self.assertFalse(plan["business_simulation"])
                self.assertEqual(plan["row"], current["data"]["flights"][0])
        post.assert_called_once_with("/api/flight/detail", {"flightNo": "FM9101", "flightDate": "2026-11-26"},
                                     production=True)

    def test_production_delay_and_arrival_use_published_times(self):
        response = original()
        row = response["data"]["flights"][0]
        row.update(FlightState="延误", FlightDeptimeReadyDate="2026-11-26 18:42:00")
        with patch.object(api, "post", return_value=response):
            plan = api.prepare(**self.args(), production=True, phase="delay")
        self.assertEqual(plan["effective_depart"], dt.datetime(2026, 11, 26, 18, 42))
        self.assertEqual(plan["row"]["FlightState"], "延误")

        row.update(FlightState="到达", FlightArrtimeDate="2026-11-26 20:48:00", BaggageID="34")
        with patch.object(api, "post", return_value=response):
            plan = api.prepare(**self.args(), production=True, phase="baggage")
        self.assertEqual(plan["arrive"], dt.datetime(2026, 11, 26, 20, 48))

    def test_production_delay_auto_search_queries_offline_candidates(self):
        response = original()
        row = response["data"]["flights"][0]
        row.update(FlightState="延误", FlightDeptimeReadyDate="2026-11-26 18:42:00")
        boarding_closed = copy.deepcopy(response)
        boarding_closed["data"]["flights"][0].update(FlightNo="MU517", BoardState="登机结束")
        groups = [("上海出发", [("上海", "北京")])]
        scheduled = [{"no": "MU517", "dep_t": "18:00"}, {"no": "FM9101", "dep_t": "18:15"}]
        with patch.object(api.flight_routes, "route_groups", return_value=groups), \
                patch.object(api.flight_routes, "candidates", return_value=scheduled), \
                patch.object(api, "post", side_effect=[boarding_closed, response]) as post:
            plan = api.prepare(**dict(self.args(), number=""), production=True, phase="delay")
        self.assertEqual(plan["query"]["flightNo"], "FM9101")
        self.assertIn("已结束登机", plan["skipped"][0])
        self.live_search.assert_not_called()
        self.assertEqual(post.call_args_list[-1].args, ("/api/flight/detail", plan["query"]))
        self.assertTrue(all(call.kwargs == {"production": True} for call in post.call_args_list))

    def test_production_delay_search_stops_when_detail_request_stalls(self):
        with patch.object(api, "_DELAY_QUERY_SECONDS", 0), \
                patch.object(api._delay_queries, "submit", return_value=Future()):
            with self.assertRaisesRegex(UiError, "未找到符合提醒窗口的已公布延误航班"):
                api.prepare(**self.args(), production=True, phase="delay")

    def test_production_transfer_seeds_in_arrival_window_without_a_second_time_jump(self):
        day = dt.date(2026, 11, 26)
        plan = dict(query={"flightNo": "FM9101"}, depart=dt.datetime(2026, 11, 26, 6),
                    arrive=dt.datetime(2026, 11, 26, 8, 20, 30), row={},
                    business_simulation=False, server_restored=False)
        runner = Mock()
        runner.confirm.return_value = True
        with patch.object(transfer, "device_date", return_value=day), \
             patch.object(api, "prepared_data", return_value=nullcontext(plan)), \
             patch.object(api, "post") as post, \
             patch.object(transfer, "set_system_datetime") as clock, \
             patch.object(transfer, "insert_sms") as sms, \
             patch.object(transfer, "ensure_home_before_confirm"), \
             patch.object(transfer.card_probe, "find_card_fast", return_value=Mock(texts=["航班已抵达"])):
            dev = Mock()
            calls = Mock()
            calls.attach_mock(clock, "clock")
            calls.attach_mock(sms, "sms")
            result = transfer._run_real(dev, runner, page="index.json", wait_sec=60,
                                        flight_no="FM9101", flight_source="query", manual={}, sms_writer="auto")
        self.assertEqual([call[0] for call in calls.mock_calls], ["clock", "sms"])
        clock.assert_called_once_with(dev, runner, day, 8, 21)
        post.assert_not_called()
        self.assertTrue(result["ok"])

    def test_transfer_auto_skips_arrived_and_closed_before_query(self):
        records = [{"id": "MU136_2026-11-26", "facts": {"actArr": 123}},
                   {"id": "MU168_2026-11-26", "closed": True}]
        flights = [(no, "", "") for no in ("MU136", "MU168", "FM9101")]
        data = original()
        data["data"]["flights"][0].update(FlightState="到达", FlightArrtimeDate="2026-11-26 20:29:00")
        with patch.object(api, "_candidate_flights", return_value=iter(flights)), \
             patch.object(api, "post", return_value=data) as post:
            plan = api.prepare(**dict(self.args(), number=""), production=True,
                               phase="transfer", records=records)
        self.assertEqual(plan["query"]["flightNo"], "FM9101")
        post.assert_called_once()

    def test_transfer_baggage_only_finishes_without_recording_transfer(self):
        day = dt.date(2026, 11, 26)
        plan = dict(query={"flightNo": "FM9101"}, depart=dt.datetime(2026, 11, 26, 6),
                    arrive=dt.datetime(2026, 11, 26, 8, 20), row={},
                    business_simulation=False, server_restored=False)
        runner = Mock()
        baggage = Mock(texts=["FM9101", "8", "Baggage carousel"])
        with patch.object(transfer, "device_date", return_value=day), \
             patch.object(api, "prepared_data", return_value=nullcontext(plan)), \
             patch.object(transfer, "set_system_datetime"), patch.object(transfer, "insert_sms"), \
             patch.object(transfer, "ensure_home_before_confirm"), \
             patch.object(transfer.card_probe, "find_card_fast", side_effect=[baggage, None]):
            result = transfer._run_real(Mock(), runner, page="index.json", wait_sec=60,
                                        flight_no="", flight_source="query", manual={}, sms_writer="auto")
        self.assertTrue(result["ok"])
        self.assertEqual(result["detected_card"], "baggage_carousel")
        runner.confirm.assert_not_called()
        runner.shot.assert_not_called()

    def test_transfer_prefers_transfer_after_baggage(self):
        baggage = Mock(texts=["FM9101", "8", "行李转盘"])
        target = Mock(texts=["航班已抵达"])
        with patch.object(transfer.card_probe, "find_card_fast", side_effect=[baggage, target]):
            hit, _ = transfer._find_arrival_card(Mock(), Mock(), "FM9101", float("inf"))
        self.assertIs(hit, target)

    def test_production_transfer_rejects_explicit_closed_trip_before_query(self):
        records = [{"id": "FM9101_2026-11-26", "closed": True}]
        with patch.object(api, "post") as post:
            with self.assertRaisesRegex(UiError, "FM9101 的抵达行程已被手机关闭"):
                api.prepare(**self.args(), production=True, phase="transfer", records=records)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
