import os
import tempfile
import unittest
from unittest.mock import patch
import app.domain.run_history as run_history


class RunHistoryTest(unittest.TestCase):
    def test_actual_sms_path_wins_over_negative_mock_description(self):
        run = dict(scenario="flight_reminder", started_at=1, finished_at=3,
                   result=dict(ok=True, path="sms"))
        with patch.object(run_history, "merge") as save:
            run_history.record_run("phone", run, [dict(id="flight_reminder", desc="不回退直投")])
            self.assertEqual(save.call_args.args[0][0]["method"], "短信感知")
        run["result"] = dict(ok=True, path="mock")
        with patch.object(run_history, "merge") as save:
            run_history.record_run("phone", run, [dict(id="flight_reminder", desc="短信")])
            self.assertEqual(save.call_args.args[0][0]["method"], "Mock 直投")

    def test_record_run_links_only_well_formed_diagnostic_ids(self):
        run = dict(scenario="demo", started_at=1, finished_at=3, result=dict(ok=True))
        with patch.object(run_history, "merge") as save:
            run_history.record_run("phone", run, [dict(id="demo", title="Demo")], diagnostic_id="0123456789abcdef")
            self.assertEqual(save.call_args.args[0][0]["diagnosticId"], "0123456789abcdef")
        for bad in (None, "", "../0123456789abcdef", "0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0", 123):
            with self.subTest(bad=bad), patch.object(run_history, "merge") as save:
                run_history.record_run("phone", run, [dict(id="demo", title="Demo")], diagnostic_id=bad)
                self.assertNotIn("diagnosticId", save.call_args.args[0][0])

    def test_merge_persists_diagnostic_link_and_drops_malformed_values(self):
        base = dict(key="k1", scenarioId="demo", title="Demo", group="测试",
                    method="系统事件", serial="S1", ok=True, ts=1000, durationSec=2)
        good = dict(base, key="good", diagnosticId="fedcba9876543210")
        plain = dict(base, key="plain")
        wrong = dict(base, key="wrong", diagnosticId="../bad")
        numbered = dict(base, key="numbered", diagnosticId=123)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PHONE_REMOTE_STATE": tmp}):
            rows = run_history.merge([good, plain, wrong, numbered])
            by_key = {row["key"]: row for row in rows}
            self.assertEqual(by_key["good"]["diagnosticId"], "fedcba9876543210")
            self.assertNotIn("diagnosticId", by_key["plain"])
            self.assertNotIn("diagnosticId", by_key["wrong"])
            self.assertNotIn("diagnosticId", by_key["numbered"])
            again = {row["key"]: row for row in run_history.list_records()}
            self.assertEqual(again, by_key)
