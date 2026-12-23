import datetime as dt
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.devices.phone_ctl import UiError
import app.scenarios.scenario_train_gate_api as scenario_train_gate_api
import app.scenarios.scenario_train_sms as scenario_train_sms
import app.domain.train_quota as train_quota
import app.domain.trip_environment as trip_environment


TODAY = dt.date(2026, 12, 2)
TOMORROW = TODAY + dt.timedelta(days=1)
SHANGHAI = dt.timezone(dt.timedelta(hours=8))


def count_on(day, count):
    time = dt.datetime.combine(day, dt.time(23, 50), tzinfo=SHANGHAI)
    return int(time.timestamp() * 1000), count


def response(number, **extra):
    return {"data": {"status": "SUCCESS", "trains": [
        dict(train=number, schDeptime=f"{TOMORROW} 10:00", **extra),
    ]}}


class TrainQuotaTest(unittest.TestCase):
    def test_scope_matches_the_three_real_pages(self):
        for scenario in ("train_first_show", "train_gate", "train_gate_change"):
            self.assertTrue(train_quota.applies(scenario, {"mode": "real"}))
            self.assertFalse(train_quota.applies(scenario, {"mode": "mock"}))
        self.assertFalse(train_quota.applies("train_transfer_ride", {"mode": "real"}))
        self.assertFalse(train_quota.applies("train_change", {"mode": "real"}))
        self.assertTrue(train_quota.applies("train_first_show", {}))
        self.assertFalse(train_quota.applies("train_gate_change", {}))

    def test_counter_reads_uncheckpointed_wal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dispatch.db"
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA wal_autocheckpoint=0")
                connection.execute("CREATE TABLE intent_limit_info (intentId, firstDispatchTime, dispatchCount)")
                connection.execute(
                    "INSERT INTO intent_limit_info VALUES (?, ?, ?)",
                    ("transsion.intent.aitips.AITIPS_Train_Reminder_China", *count_on(TODAY, 2)),
                )
                connection.commit()
                with patch.object(train_quota, "_read_file", side_effect=lambda _d, suffix="":
                                  Path(str(path) + suffix).read_bytes()):
                    self.assertEqual(train_quota.read_counter(Mock()), count_on(TODAY, 2))

    def test_uninitialized_counter_has_no_records(self):
        with patch.object(train_quota, "_read_file", return_value=b""):
            self.assertIsNone(train_quota.read_counter(Mock()))

    def test_previous_day_does_not_skip_current_day(self):
        with patch.object(train_quota, "device_date", return_value=TODAY), \
             patch.object(train_quota.fast_clock, "device_timezone", return_value=SHANGHAI), \
             patch.object(train_quota, "read_counter", return_value=count_on(TODAY - dt.timedelta(days=1), 2)), \
             patch.object(train_quota, "post") as post, \
             patch.object(train_quota, "set_system_datetime") as clock:
            self.assertEqual(train_quota.prepare_run(Mock(), "train_first_show", {}, Mock(), None), {})
        post.assert_not_called()
        clock.assert_not_called()

    def test_full_quota_picks_next_day_route_with_published_gate(self):
        rows = [{"no": "G1", "from_station": "上海虹桥"}, {"no": "G2", "from_station": "上海南"}]
        log = Mock()
        with patch.object(train_quota, "device_date", side_effect=(TODAY, TOMORROW)), \
             patch.object(train_quota.fast_clock, "device_timezone", return_value=SHANGHAI), \
             patch.object(train_quota, "read_counter", return_value=count_on(TODAY, 2)), \
             patch.object(train_quota.train_routes, "search", return_value=rows) as search, \
             patch.object(scenario_train_gate_api, "post",
                          side_effect=[response("G1"), response("G2", ticketChecker="4A")]) as post, \
             patch.object(train_quota, "set_system_datetime") as clock, \
             patch.object(train_quota, "dispatch") as dispatch, patch.object(train_quota, "pause"):
            changed = train_quota.prepare_run(
                Mock(), "train_gate_change",
                {"train_no": "G1", "dep_city": "上海", "arr_city": "杭州", "travel_date": TODAY.isoformat()},
                log, None,
            )
        search.assert_called_once_with(TOMORROW, "上海", "杭州", limit=40)
        self.assertTrue(all(call.kwargs.get("production") is True for call in post.call_args_list))
        self.assertEqual(changed, {"travel_date": TOMORROW.isoformat(), "train_no": "G2",
                                   "train_station": "上海南", "dep_city": "", "arr_city": ""})
        self.assertEqual(clock.call_args.args[2:], (TOMORROW, 6, 57))
        self.assertEqual(dispatch.call_args.args[-1], "TIME_TICK")

    def test_full_quota_missing_gate_leaves_phone_date_alone(self):
        with patch.object(train_quota, "device_date", return_value=TODAY), \
             patch.object(train_quota.fast_clock, "device_timezone", return_value=SHANGHAI), \
             patch.object(train_quota, "read_counter", return_value=count_on(TODAY, 2)), \
             patch.object(train_quota, "post", return_value=response("G1")), \
             patch.object(train_quota, "set_system_datetime") as clock:
            with self.assertRaisesRegex(UiError, "已公布检票口"):
                train_quota.prepare_run(Mock(), "train_gate",
                                        {"train_no": "G1", "train_station": "上海虹桥"}, Mock(), None)
        clock.assert_not_called()

    def test_blank_gate_change_parameters_roll_over_in_national_mode(self):
        trip = SimpleNamespace(query={"trainNumber": "G2", "trainStation": "上海南"},
                               depart=dt.datetime.combine(TOMORROW, dt.time(10)))
        with patch.object(train_quota, "device_date", side_effect=(TODAY, TOMORROW)), \
             patch.object(train_quota.fast_clock, "device_timezone", return_value=SHANGHAI), \
             patch.object(train_quota, "read_counter", return_value=count_on(TODAY, 2)), \
             patch.object(train_quota, "select_gate_trip", return_value=trip) as select, \
             patch.object(train_quota, "set_system_datetime"), patch.object(train_quota, "dispatch"), \
             patch.object(train_quota, "pause"):
            changed = train_quota.prepare_run(Mock(), "train_gate_change", {}, Mock(), None)
        self.assertEqual(select.call_args.args[0], TOMORROW)
        self.assertEqual(select.call_args.kwargs["number"], "")
        self.assertEqual(changed["train_no"], "G2")

    def test_gate_change_needs_two_free_slots(self):
        # 常态卡 + 变更卡各查一次 TACS 日限，只剩 1 次时变更卡会被 `filter by limit` 丢掉。
        self.assertEqual(train_quota.needed_slots("train_gate_change"), 2)
        self.assertEqual(train_quota.needed_slots("train_gate"), 1)
        self.assertEqual(train_quota.needed_slots("train_first_show"), 1)

    def test_one_slot_left_rolls_over_instead_of_running(self):
        with patch.object(train_quota, "device_date", return_value=TODAY), \
             patch.object(train_quota.fast_clock, "device_timezone", return_value=SHANGHAI), \
             patch.object(train_quota, "read_counter", return_value=count_on(TODAY, 1)), \
             patch.object(train_quota, "_next_trip", side_effect=UiError("次日无车")) as trip, \
             patch.object(train_quota, "set_system_datetime") as clock:
            with self.assertRaisesRegex(UiError, "本次运行需要 2 次下发"):
                train_quota.prepare_run(Mock(), "train_gate_change", {}, Mock(), None)
        trip.assert_called_once()
        clock.assert_not_called()

    def test_auto_change_continues_until_one_route_has_two_compatible_trains(self):
        def train(number, station, depart):
            return dict(no=number, from_station=station, dep_t=depart)

        shanghai = [train("G1", "上海虹桥", "09:00")]
        other = [train("G2", "重庆北", "10:00"), train("G3", "重庆西", "11:00"),
                 train("G4", "重庆北", "11:45")]
        times = {row["no"]: row["dep_t"] for row in shanghai + other}
        def lookup(_path, query):
            number = query["trainNumber"]
            plan = response(number)
            plan["data"]["trains"][0]["schDeptime"] = f"{TOMORROW} {times[number]}"
            return plan

        with patch.object(scenario_train_sms.train_routes, "candidate_batches", return_value=[shanghai, other]), \
                patch.object(scenario_train_sms, "post", side_effect=lookup):
            number, station, _, other_number, _ = scenario_train_sms.select_sms_trip(TOMORROW, Mock(), kind="change")
        self.assertEqual((number, station, other_number), ("G2", "重庆北", "G4"))

    def test_transfer_watches_only_its_own_card(self):
        runner = Mock()
        runner.confirm.return_value = True
        hit = SimpleNamespace(texts=("火车将发车",))
        with patch.object(scenario_train_sms, "Runner", return_value=runner), \
             patch.object(scenario_train_sms, "require_root"), \
             patch.object(scenario_train_sms, "ensure_fans_pipeline"), \
             patch.object(trip_environment, "ensure_prod_cloud"), \
             patch.object(scenario_train_sms, "device_date", return_value=TODAY), \
             patch.object(scenario_train_sms.transfer_apps, "ensure_real", return_value="taxi"), \
             patch.object(scenario_train_sms, "query_trip", return_value=dt.datetime.combine(TODAY, dt.time(10))), \
             patch.object(scenario_train_sms, "_prepare"), patch.object(scenario_train_sms, "set_clock"), \
             patch.object(scenario_train_sms, "write_and_parse"), patch.object(scenario_train_sms, "dispatch"), \
             patch.object(scenario_train_sms, "watch", return_value=hit) as watch:
            result = scenario_train_sms.run(Mock(), kind="transfer")
        self.assertTrue(result["ok"])
        self.assertEqual(watch.call_count, 1)
        self.assertTrue(watch.call_args.kwargs["transfer"])


if __name__ == "__main__":
    unittest.main()
