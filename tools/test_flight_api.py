import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import scenario_flight_api as api
from phone_ctl import UiError


def original():
    return {"code": 0, "data": {"status": "SUCCESS", "dataUpdateSource": "QUERY",
        "flights": [{"FlightNo": "FM9101", "FlightDeptimePlanDate": "2026-11-26 18:15:00",
                     "FlightArrtimePlanDate": "2026-11-26 20:30:00", "FlightState": "起飞",
                     "FlightDeptimeDate": "2026-11-26 18:27:39", "FlightDepAirport": "上海虹桥"}]}}


class FlightApiTest(unittest.TestCase):
    def args(self):
        return dict(day=dt.date(2026, 11, 26), number="FM9101", source="query", lead_hours=6, manual={})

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
            self.assertEqual([c.args[0] for c in post.call_args_list], ["/api/flight/detail"])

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
            self.assertEqual([c.args[0] for c in post.call_args_list], ["/api/flight/detail"])

    def run_transaction(self, fail_body=False, fail_prepare=False, fail_restore=False):
        current = original()
        calls = []
        def post(path, body):
            nonlocal current
            calls.append((path, copy.deepcopy(body)))
            if path == "/api/flight/detail":
                return copy.deepcopy(current)
            current = copy.deepcopy(body)
            if fail_prepare and current["data"]["dataUpdateSource"] == "PUSH":
                raise UiError("write result uncertain")
            if fail_restore and current["data"]["dataUpdateSource"] == "QUERY":
                raise UiError("restore unavailable")
            return {"code": 0}
        dev, runner = Mock(), Mock()
        dev.shell.return_value = "cloud_environment_type=1"
        with tempfile.TemporaryDirectory() as folder, patch.object(api, "post", side_effect=post), \
                patch.object(api, "state_dir", return_value=Path(folder)):
            def run():
                with api.prepared_data(dev, runner, **self.args()):
                    if fail_body:
                        raise UiError("stopped / quota retained")
            if fail_body or fail_prepare or fail_restore:
                with self.assertRaises(UiError):
                    run()
            else:
                run()
            saved = json.loads(next(Path(folder).rglob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(saved["restored"], not fail_restore)
            self.assertEqual(saved["original"], original())
        self.assertEqual(api._business(current), api._business(original()))
        writes = [body for path, body in calls if path == "/internal/test-data/flight"]
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[-1]["data"], original()["data"])
        return calls

    def test_success_restores_and_verifies(self):
        self.run_transaction()

    def test_cancel_or_quota_failure_still_restores(self):
        self.run_transaction(fail_body=True)

    def test_uncertain_prepare_write_still_restores(self):
        self.run_transaction(fail_prepare=True)

    def test_restore_failure_retains_recovery_snapshot(self):
        self.run_transaction(fail_restore=True)

    def test_production_environment_never_writes(self):
        dev = Mock(); dev.shell.return_value = "cloud_environment_type=0"
        with patch.object(api, "post") as post:
            with self.assertRaises(UiError):
                with api.prepared_data(dev, Mock(), **self.args()):
                    self.fail("production must be rejected")
            post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
