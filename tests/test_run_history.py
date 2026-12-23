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
