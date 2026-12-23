"""Runner integration: every settled attempt links a sanitized diagnostics bundle."""
from __future__ import annotations

import io
import json
import os
import tempfile
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from app.devices.phone_ctl import ScenarioStopped
from app.domain import run_history
from app.infra import diagnostics
from app.runtime import context, runner

SERIAL = "RUNNER-SERIAL-ABC123456789"
SID = "diagnostics_probe"


class DiagnosticsRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"PHONE_REMOTE_STATE": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _run(self, outcome="ok", *, save_error=False):
        def run(dev, emit, **kwargs):
            emit({"t": "log", "msg": "diag-marker token=tok_runtime_secret_9876"})
            self.assertIs(dev.control["stop"], False)
            if outcome == "error":
                raise RuntimeError("boom token=tok_trace_secret_321")
            if outcome == "stopped":
                raise ScenarioStopped("用户结束场景")
            return {"ok": True, "summary": "diagnostics probe complete"}

        sce = {"id": SID, "title": "诊断探针", "tag": "测试", "group": "测试",
               "desc": "offline runner diagnostics test", "params": [], "specs": [],
               "module": SimpleNamespace(run=run)}
        session = context.Session(SERIAL)
        dev = SimpleNamespace(control=None)
        patches = [
            patch.dict(context._SESSIONS, {SERIAL: session}),
            patch.object(runner, "SCENARIOS", [sce]),
            patch.object(runner, "SCENARIOS_BY_ID", {SID: sce}),
            patch.object(runner, "get_device", return_value=dev),
            patch.object(context.app_log, "event"),
            patch.object(runner.app_log, "exception"),
            patch.object(runner.traceback, "print_exc"),
        ]
        if save_error:
            patches.append(patch.object(runner.diagnostics, "save_run_bundle", side_effect=OSError("disk full")))
        for item in patches:
            item.start()
        # Emit the pre-run marker only after app_log.event is stubbed: writing a
        # real log would keep a Windows file handle open inside the temp state.
        session.log("before-run token=tok_before_secret_1111")
        session.run.update(running=True, scenario=SID, started_at=time.time() - 1.0)
        try:
            runner._run_scenario(SERIAL, SID, {"wait_sec": 5, "note": "token=tok_param_secret_7654"})
        finally:
            for item in reversed(patches):
                item.stop()
        return session

    def _bundle_for(self, records):
        row = records[-1]
        self.assertIn("diagnosticId", row)
        bid = row["diagnosticId"]
        path = diagnostics.bundle_path(bid)
        self.assertIsNotNone(path)
        with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as zf:
            self.assertIsNone(zf.testzip())
            files = {name: zf.read(name) for name in zf.namelist()}
        manifest = json.loads(files["manifest.json"])
        archive_text = b"\n".join(files.values()).decode("utf-8")
        return row, manifest, files, archive_text

    def test_success_bundle_is_linked_and_scoped_to_this_run(self):
        session = self._run("ok")
        self.assertIsNone(session.run["error"])
        self.assertTrue(session.run["result"]["ok"])
        records = run_history.list_records()
        self.assertEqual(len(records), 1)
        row, manifest, files, text = self._bundle_for(records)
        self.assertTrue(row["ok"])
        self.assertEqual(row["scenarioId"], SID)
        self.assertEqual(manifest["outcome"], {"status": "completed", "ok": True})
        self.assertEqual(manifest["appVersion"], runner._START_VERSION)
        self.assertEqual(manifest["scenario"]["title"], "诊断探针")
        self.assertNotIn("error.txt", files)
        self.assertNotIn("tok_before_secret_1111", text)
        self.assertNotIn("tok_param_secret_7654", text)
        self.assertNotIn("tok_runtime_secret_9876", text)
        self.assertNotIn(SERIAL, text)
        self.assertIn("diag-marker", text)
        events = [json.loads(line) for line in files["events.jsonl"].decode("utf-8").splitlines()]
        self.assertTrue(any(e.get("t") == "done" for e in events))
        self.assertTrue(all(e.get("id", 0) > 0 for e in events))
        self.assertNotIn("before-run", text)

    def test_exception_bundle_contains_sanitized_traceback(self):
        session = self._run("error")
        self.assertIn("boom", session.run["error"])
        records = run_history.list_records()
        row, manifest, files, text = self._bundle_for(records)
        self.assertFalse(row["ok"])
        self.assertEqual(manifest["outcome"], {"status": "failed", "ok": False})
        self.assertIn("error.txt", files)
        self.assertIn("RuntimeError", files["error.txt"].decode("utf-8"))
        self.assertNotIn("tok_trace_secret_321", text)
        self.assertNotIn("tok_runtime_secret_9876", text)
        self.assertNotIn(SERIAL, text)

    def test_stopped_bundle_has_no_traceback_and_is_marked_failed(self):
        session = self._run("stopped")
        self.assertEqual(session.run["error"], "用户结束场景")
        records = run_history.list_records()
        row, manifest, files, text = self._bundle_for(records)
        self.assertFalse(row["ok"])
        self.assertEqual(manifest["outcome"], {"status": "failed", "ok": False})
        self.assertNotIn("error.txt", files)
        self.assertIn("用户结束场景", text)

    def test_bundle_failure_never_breaks_run_result_or_history(self):
        session = self._run("ok", save_error=True)
        self.assertTrue(session.run["result"]["ok"])
        self.assertIsNone(session.run["error"])
        records = run_history.list_records()
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["ok"])
        self.assertNotIn("diagnosticId", records[0])


if __name__ == "__main__":
    unittest.main()
